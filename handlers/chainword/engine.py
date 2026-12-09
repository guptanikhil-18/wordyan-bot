"""
handlers/chainword/engine.py
----------------------------
Stateful turn engine and game-mode rules for ChainWord (/chain).
Tracks per-chat matches, used words, turn order, round progression,
cumulative word lengths, constraints, and per-turn/lobby asyncio tasks.
"""

import asyncio
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from handlers.chainword.dictionary import (
    CHAIN_MIN_WORD_LEN,
    CHAIN_WORDS,
    get_random_start_word,
    has_playable_word,
    pick_playable_banned_letter,
    pick_playable_required_letter,
)

CHAIN_LOBBY_TIMEOUT: int = 45
CHAIN_MIN_PLAYERS: int = 2


def _current_task_or_none() -> Optional[asyncio.Task]:
    try:
        return asyncio.current_task()
    except RuntimeError:
        return None


CHAIN_MODES: Dict[str, Tuple[str, int, str]] = {
    "classic": (
        "🔥 Classic",
        20,
        "20s turn • Min length increases +1 every round (3 → 4 → 5...) • Timeout eliminates",
    ),
    "elimination": (
        "📏 Elimination",
        20,
        "20s turn • Longest words win • Lowest cumulative length eliminated each round",
    ),
    "banned": (
        "🚫 Banned Letter",
        20,
        "20s turn • Classic rules + 1 random banned letter each round",
    ),
    "required": (
        "🎯 Required Letter",
        20,
        "20s turn • Classic rules + 1 random required letter each round",
    ),
    "chaos": (
        "⚡ Chaos Mode",
        15,
        "15s fast turn • Random constraint every single turn (Banned / Required / Min Length)",
    ),
}


@dataclass
class ChainPlayer:
    user_id: int
    username: Optional[str]
    first_name: str
    is_alive: bool = True
    words_played: int = 0
    longest_word: str = ""


@dataclass
class ChainMatch:
    chat_id: int
    host_id: int
    mode: str
    turn_time_limit: int
    is_lobby: bool = True
    is_active: bool = True
    players: Dict[int, ChainPlayer] = field(default_factory=dict)
    used_words: Set[str] = field(default_factory=set)
    current_word: str = ""
    turn_order: List[int] = field(default_factory=list)
    current_turn_idx: int = 0
    round_num: int = 1
    cumulative_lengths: Dict[int, int] = field(default_factory=dict)
    min_length: int = CHAIN_MIN_WORD_LEN
    banned_letter: Optional[str] = None
    required_letter: Optional[str] = None
    chaos_constraint: Optional[str] = None
    turn_token: int = 0
    lobby_render_seq: int = 0
    timer_task: Optional[asyncio.Task] = None
    lobby_task: Optional[asyncio.Task] = None
    lobby_message_id: Optional[int] = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    lobby_ui_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def alive_players(self) -> List[ChainPlayer]:
        return [p for p in self.players.values() if p.is_alive]

    @property
    def current_player_id(self) -> Optional[int]:
        if self.is_lobby or not self.is_active:
            return None
        if 0 <= self.current_turn_idx < len(self.turn_order):
            return self.turn_order[self.current_turn_idx]
        return None


class ChainWordEngine:
    """Manages active ChainWord lobbies and running matches per group chat."""

    def __init__(self) -> None:
        self.matches: Dict[int, ChainMatch] = {}

    def get_match(self, chat_id: int) -> Optional[ChainMatch]:
        return self.matches.get(chat_id)

    def has_active_match(self, chat_id: int) -> bool:
        m = self.matches.get(chat_id)
        return bool(m and m.is_active)

    def is_active_turn_player(self, chat_id: int, user_id: int) -> bool:
        m = self.matches.get(chat_id)
        if not m or not m.is_active or m.is_lobby:
            return False
        return m.current_player_id == user_id

    def create_lobby(
        self,
        chat_id: int,
        host_id: int,
        host_username: Optional[str],
        host_first_name: str,
        mode: str,
    ) -> Optional[ChainMatch]:
        if chat_id in self.matches or mode not in CHAIN_MODES:
            return None
        _, time_limit, _ = CHAIN_MODES[mode]
        match = ChainMatch(
            chat_id=chat_id,
            host_id=host_id,
            mode=mode,
            turn_time_limit=time_limit,
        )
        match.players[host_id] = ChainPlayer(
            user_id=host_id,
            username=host_username,
            first_name=host_first_name,
        )
        match.cumulative_lengths[host_id] = 0
        self.matches[chat_id] = match
        return match

    def join_lobby(
        self,
        chat_id: int,
        user_id: int,
        username: Optional[str],
        first_name: str,
    ) -> Tuple[bool, str]:
        m = self.matches.get(chat_id)
        if not m or not m.is_active:
            return False, "No active ChainWord lobby in this chat."
        if not m.is_lobby:
            return False, "Match has already started!"
        if user_id in m.players:
            return False, "You are already in the lobby."

        m.players[user_id] = ChainPlayer(
            user_id=user_id,
            username=username,
            first_name=first_name,
        )
        m.cumulative_lengths[user_id] = 0
        m.lobby_render_seq += 1
        return True, "Joined"

    def cleanup_match(self, chat_id: int) -> Optional[ChainMatch]:
        m = self.matches.pop(chat_id, None)
        if not m:
            return None
        m.is_active = False
        m.turn_token += 1
        current_task = _current_task_or_none()
        if m.lobby_task and not m.lobby_task.done() and m.lobby_task != current_task:
            m.lobby_task.cancel()
        if m.timer_task and not m.timer_task.done() and m.timer_task != current_task:
            m.timer_task.cancel()
        return m

    @staticmethod
    def _playable_min_len(start_letter: str, target_min_len: int, used_words: Set[str]) -> int:
        min_len = max(CHAIN_MIN_WORD_LEN, min(22, target_min_len))
        while min_len > CHAIN_MIN_WORD_LEN and not has_playable_word(start_letter, min_len, used_words):
            min_len -= 1
        return min_len

    @classmethod
    def prepare_round_constraints(cls, match: ChainMatch) -> None:
        last_ch = match.current_word[-1]
        if match.mode == "classic":
            match.min_length = cls._playable_min_len(last_ch, 2 + match.round_num, match.used_words)
            match.banned_letter = None
            match.required_letter = None
        elif match.mode == "elimination":
            match.min_length = CHAIN_MIN_WORD_LEN
            match.banned_letter = None
            match.required_letter = None
        elif match.mode == "banned":
            match.min_length = cls._playable_min_len(last_ch, 2 + match.round_num, match.used_words)
            match.required_letter = None
            match.banned_letter = pick_playable_banned_letter(
                last_ch, match.min_length, match.used_words
            )
        elif match.mode == "required":
            match.min_length = cls._playable_min_len(last_ch, 2 + match.round_num, match.used_words)
            match.banned_letter = None
            match.required_letter = pick_playable_required_letter(
                last_ch, match.min_length, match.used_words
            )
        elif match.mode == "chaos":
            pass

    @classmethod
    def prepare_turn_constraints(cls, match: ChainMatch) -> None:
        if match.mode != "chaos":
            return
        last_ch = match.current_word[-1]
        choice = random.choice(["banned", "required", "min_len"])
        match.chaos_constraint = choice
        if choice == "banned":
            match.min_length = CHAIN_MIN_WORD_LEN
            match.required_letter = None
            match.banned_letter = pick_playable_banned_letter(
                last_ch, CHAIN_MIN_WORD_LEN, match.used_words
            )
        elif choice == "required":
            match.min_length = CHAIN_MIN_WORD_LEN
            match.banned_letter = None
            match.required_letter = pick_playable_required_letter(
                last_ch, CHAIN_MIN_WORD_LEN, match.used_words
            )
        else:
            match.banned_letter = None
            match.required_letter = None
            match.min_length = cls._playable_min_len(last_ch, 3 + match.round_num, match.used_words)

    def begin_match(self, match: ChainMatch) -> Tuple[bool, str]:
        if len(match.players) < CHAIN_MIN_PLAYERS:
            return False, f"Need at least {CHAIN_MIN_PLAYERS} players to start!"

        start_word = get_random_start_word()
        if not start_word:
            return False, "ChainWord dictionary is empty or not loaded."

        current_task = _current_task_or_none()
        if match.lobby_task and not match.lobby_task.done() and match.lobby_task != current_task:
            match.lobby_task.cancel()

        match.is_lobby = False
        match.current_word = start_word
        match.used_words = {start_word}
        match.turn_order = list(match.players.keys())
        match.current_turn_idx = 0
        match.round_num = 1
        match.cumulative_lengths = {uid: 0 for uid in match.turn_order}

        self.prepare_round_constraints(match)
        self.prepare_turn_constraints(match)
        return True, ""

    @staticmethod
    def validate_and_apply_word(
        match: ChainMatch, user_id: int, raw_text: str
    ) -> Tuple[bool, str]:
        from utils.ui_theme import format_rule_warning

        word = raw_text.strip().upper()
        if not word.isascii() or not word.isalpha():
            return False, format_rule_warning(
                "INVALID WORD",
                "Word must contain only English A–Z letters.",
                subject=word,
            )

        needed_start = match.current_word[-1]
        if word[0] != needed_start:
            return False, format_rule_warning(
                "WRONG START LETTER",
                f"Word must start with <code>{needed_start}</code>.",
                subject=word,
            )

        if len(word) < match.min_length:
            return False, format_rule_warning(
                "TOO SHORT",
                f"Minimum length is <code>{match.min_length}</code> letters.",
                subject=word,
            )

        if match.banned_letter and match.banned_letter in word:
            return False, format_rule_warning(
                "BANNED LETTER",
                f"Word cannot contain banned letter <code>{match.banned_letter}</code>.",
                subject=word,
            )

        if match.required_letter and match.required_letter not in word:
            return False, format_rule_warning(
                "MISSING LETTER",
                f"Word must include required letter <code>{match.required_letter}</code>.",
                subject=word,
            )

        if word in match.used_words:
            return False, format_rule_warning(
                "ALREADY USED",
                "This word has already been played in this match.",
                subject=word,
            )

        if word not in CHAIN_WORDS:
            return False, format_rule_warning(
                "NOT IN DICTIONARY",
                "Word is not in the ChainWord dictionary.",
                subject=word,
            )

        # Valid word: cancel active timer & update state
        current_task = _current_task_or_none()
        if match.timer_task and not match.timer_task.done() and match.timer_task != current_task:
            match.timer_task.cancel()
        match.turn_token += 1

        match.used_words.add(word)
        match.current_word = word

        player = match.players[user_id]
        player.words_played += 1
        if len(word) > len(player.longest_word):
            player.longest_word = word
        match.cumulative_lengths[user_id] = match.cumulative_lengths.get(user_id, 0) + len(word)

        match.current_turn_idx += 1
        return True, word

    @staticmethod
    def participants_snapshot(match: ChainMatch) -> List[dict]:
        return [
            {
                "user_id": p.user_id,
                "username": p.username,
                "first_name": p.first_name,
                "words_played": p.words_played,
                "longest_word": p.longest_word,
            }
            for p in match.players.values()
        ]


chain_engine = ChainWordEngine()
