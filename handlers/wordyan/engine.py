"""
handlers/wordyan/engine.py
--------------------------
Wordyan game engine (Wordle-style 4/5/6-letter guessing) and
Wordyan's 8-tier rank helper functions.
"""

import random
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Set, List, Tuple, Optional

from game_settings import (
    WORDYAN_MAX_GUESSES,
    WORDYAN_VALID_LENGTHS,
    WORDYAN_MAX_RANK,
    WORDYAN_RANKS,
)


@dataclass
class WordyanSession:
    starter_id: int
    chat_id: int
    word_length: int
    secret_word: str
    start_time: float = field(default_factory=time.time)
    guesses: List[Tuple[str, str]] = field(default_factory=list)
    guessed_words: Set[str] = field(default_factory=set)
    discovered_yellow_letters: Set[str] = field(default_factory=set)
    discovered_green_positions: Set[Tuple[int, str]] = field(default_factory=set)
    clue_credits: Dict[int, int] = field(default_factory=dict)
    is_active: bool = True


class WordyanEngine:
    """Manages in-memory word dictionaries and active Wordyan game sessions."""

    def __init__(self):
        self.allowed_guesses: Dict[int, Set[str]] = {n: set() for n in WORDYAN_VALID_LENGTHS}
        self.allowed_targets: Dict[int, List[str]] = {n: [] for n in WORDYAN_VALID_LENGTHS}
        self.sessions: Dict[str, WordyanSession] = {}
        self.player_stats: Dict[int, Dict[int | str, int]] = {}
        self._stats_seq: Dict[int, int] = {}

    def get_stats_seq(self, user_id: int) -> int:
        return self._stats_seq.get(user_id, 0)

    def get_cached_stats(self, user_id: int) -> Dict[int | str, int]:
        return self.player_stats.get(user_id, {"total": 0, 4: 0, 5: 0, 6: 0})

    def set_cached_stats(self, user_id: int, stats: Dict[int | str, int], expected_seq: Optional[int] = None) -> None:
        if expected_seq is not None and self.get_stats_seq(user_id) != expected_seq:
            return
        self.player_stats[user_id] = {
            "total": int(stats.get("total", 0)),
            4: int(stats.get(4, 0)),
            5: int(stats.get(5, 0)),
            6: int(stats.get(6, 0)),
        }

    def bump_cached_win(self, user_id: int, length: int, points: int) -> Tuple[Dict[int | str, int], Dict[int | str, int]]:
        """Updates in-memory stats immediately on win; returns (old_stats, new_stats)."""
        old = dict(self.get_cached_stats(user_id))
        new = dict(old)
        if length in WORDYAN_VALID_LENGTHS:
            new[length] = new.get(length, 0) + points
        new["total"] = new.get("total", 0) + points
        self.player_stats[user_id] = new
        self._stats_seq[user_id] = self._stats_seq.get(user_id, 0) + 1
        return old, new

    def invalidate_cached_stats(self, user_id: int) -> None:
        self.player_stats.pop(user_id, None)
        self._stats_seq[user_id] = self._stats_seq.get(user_id, 0) + 1

    @staticmethod
    def session_key(chat_id: int, user_id: Optional[int] = None) -> str:
        """Group chats (chat_id < 0) share one session per chat; DMs isolate per user."""
        if chat_id < 0:
            return str(chat_id)
        return f"{chat_id}:{user_id}"

    def get_active_session(self, chat_id: int, user_id: int) -> Optional[WordyanSession]:
        s = self.sessions.get(self.session_key(chat_id, user_id))
        return s if s and s.is_active else None

    def has_active_session(self, chat_id: int, user_id: int) -> bool:
        return self.get_active_session(chat_id, user_id) is not None

    def has_active_chat_session(self, chat_id: int) -> bool:
        return any(s.chat_id == chat_id and s.is_active for s in self.sessions.values())

    def cancel_session(self, chat_id: int, user_id: int, force: bool = False) -> bool:
        key = self.session_key(chat_id, user_id)
        s = self.sessions.get(key)
        if s and s.is_active and (force or s.starter_id == user_id):
            del self.sessions[key]
            return True
        return False

    def cancel_chat_sessions(self, chat_id: int) -> int:
        keys = [k for k, s in self.sessions.items() if s.chat_id == chat_id and s.is_active]
        for k in keys:
            del self.sessions[k]
        return len(keys)

    def merge_allowed_guesses(self, words: Iterable[str]) -> int:
        """Merges valid 4/5/6-letter ASCII words into allowed_guesses without changing allowed_targets."""
        added = 0
        for raw in words:
            w = raw.strip().lower()
            length = len(w)
            if length in self.allowed_guesses and w.isascii() and w.isalpha():
                if w not in self.allowed_guesses[length]:
                    self.allowed_guesses[length].add(w)
                    added += 1
        return added

    def load_cache(
        self,
        word_records: List[dict],
        extra_guesses: Optional[Iterable[str]] = None,
    ) -> None:
        self.allowed_guesses = {n: set() for n in WORDYAN_VALID_LENGTHS}
        targets = {n: set() for n in WORDYAN_VALID_LENGTHS}

        for r in word_records:
            w = r["word"].lower().strip()
            length = r["word_length"]
            if length not in self.allowed_guesses:
                continue
            if r.get("is_guess_allowed", True):
                self.allowed_guesses[length].add(w)
            if r.get("is_target_allowed", True):
                targets[length].add(w)

        self.allowed_targets = {k: list(v) for k, v in targets.items()}
        if extra_guesses is not None:
            self.merge_allowed_guesses(extra_guesses)

    def add_word_memory(self, word: str, length: int, can_guess: bool, can_target: bool) -> None:
        w = word.lower().strip()
        if length not in self.allowed_guesses:
            return
        if can_guess:
            self.allowed_guesses[length].add(w)
        else:
            self.allowed_guesses[length].discard(w)

        target_set = set(self.allowed_targets[length])
        if can_target:
            target_set.add(w)
        else:
            target_set.discard(w)
        self.allowed_targets[length] = list(target_set)

    def remove_word_memory(self, word: str) -> None:
        w = word.lower().strip()
        for length in WORDYAN_VALID_LENGTHS:
            self.allowed_guesses[length].discard(w)
            self.allowed_targets[length] = [x for x in self.allowed_targets[length] if x != w]

    def start_game(self, chat_id: int, user_id: int, length: int) -> Tuple[Optional[WordyanSession], str]:
        key = self.session_key(chat_id, user_id)
        candidates = self.allowed_targets.get(length, [])
        if not candidates:
            return None, f"No {length}-letter words are available in the database."

        secret = random.choice(candidates)
        session = WordyanSession(
            starter_id=user_id,
            chat_id=chat_id,
            word_length=length,
            secret_word=secret,
        )
        self.sessions[key] = session
        return session, ""

    @staticmethod
    def evaluate_line(guess: str, secret: str) -> str:
        length = len(secret)
        tags = ["A"] * length
        counts: Dict[str, int] = {}

        for ch in secret:
            counts[ch] = counts.get(ch, 0) + 1

        # Pass 1: Green (Exact Spot)
        for i in range(length):
            if guess[i] == secret[i]:
                tags[i] = "G"
                counts[guess[i]] -= 1

        # Pass 2: Yellow (In word, wrong spot)
        for i in range(length):
            if tags[i] != "G":
                g = guess[i]
                if counts.get(g, 0) > 0:
                    tags[i] = "Y"
                    counts[g] -= 1

        row = []
        for i in range(length):
            if tags[i] == "G":
                row.append("🟢")
            elif tags[i] == "Y":
                row.append("🟡")
            else:
                row.append("⚫")

        return "".join(row)

    def submit_guess(self, chat_id: int, user_id: int, raw_text: str) -> Tuple[str, Optional[dict]]:
        key = self.session_key(chat_id, user_id)
        session = self.sessions.get(key)
        if not session or not session.is_active:
            return "IGNORE", None

        clean_text = raw_text.strip().lower()

        if " " in clean_text or not clean_text.isalpha() or len(clean_text) != session.word_length:
            return "IGNORE", None

        if clean_text in session.guessed_words:
            return "ALREADY_GUESSED", {"word": clean_text.upper()}

        if clean_text not in self.allowed_guesses[session.word_length]:
            return "INVALID_WORD", {"word": clean_text.upper(), "len": session.word_length}

        session.guessed_words.add(clean_text)
        line = self.evaluate_line(clean_text, session.secret_word)
        session.guesses.append((clean_text.upper(), line))

        # Anti-farming Clue Discovery tracking (first player to reveal new green/yellow)
        new_discoveries = 0
        for idx, tile in enumerate(line):
            ch = clean_text[idx]
            if tile == "🟢":
                pos = (idx, ch)
                if pos not in session.discovered_green_positions:
                    session.discovered_green_positions.add(pos)
                    new_discoveries += 1
            elif tile == "🟡":
                if ch not in session.discovered_yellow_letters:
                    session.discovered_yellow_letters.add(ch)
                    new_discoveries += 1
        if new_discoveries > 0:
            session.clue_credits[user_id] = session.clue_credits.get(user_id, 0) + new_discoveries

        used = len(session.guesses)
        left = WORDYAN_MAX_GUESSES - used

        data = {
            "secret": session.secret_word.upper(),
            "used": used,
            "left": left,
            "word_len": session.word_length,
            "guesses": session.guesses,
            "clue_credits": dict(session.clue_credits),
        }

        if clean_text == session.secret_word:
            elapsed = max(0.5, round(time.time() - session.start_time, 2))
            data["elapsed"] = elapsed
            session.is_active = False
            del self.sessions[key]
            return "WIN", data

        if left <= 0:
            session.is_active = False
            del self.sessions[key]
            return "LOSS", data

        return "CONTINUE", data


# ==============================================================================
# WORDYAN 8-TIER RANK SYSTEM
# ==============================================================================

def calculate_wordyan_rank(
    total_points: int,
    points_4l: int,
    points_5l: int,
    points_6l: int,
) -> int:
    """Returns highest rank (1..8) where BOTH total_points and each of 4L/5L/6L meet thresholds."""
    current_rank = 1
    for rank_num in range(1, WORDYAN_MAX_RANK + 1):
        total_req, min_each_req, _ = WORDYAN_RANKS[rank_num]
        if (
            total_points >= total_req
            and points_4l >= min_each_req
            and points_5l >= min_each_req
            and points_6l >= min_each_req
        ):
            current_rank = rank_num
        else:
            break
    return current_rank


def get_wordyan_rank_title(rank: int) -> str:
    r = max(1, min(WORDYAN_MAX_RANK, rank))
    return WORDYAN_RANKS[r][2]


def get_wordyan_rank_progress(
    total_points: int,
    points_4l: int,
    points_5l: int,
    points_6l: int,
) -> Dict[str, Any]:
    """Returns current rank title and next-rank thresholds/remaining criteria."""
    rank = calculate_wordyan_rank(total_points, points_4l, points_5l, points_6l)
    title = get_wordyan_rank_title(rank)
    is_max = rank >= WORDYAN_MAX_RANK

    if is_max:
        total_req, mode_req, next_title = WORDYAN_RANKS[WORDYAN_MAX_RANK]
        return {
            "rank": rank,
            "title": title,
            "is_max": True,
            "next_rank": WORDYAN_MAX_RANK,
            "next_title": next_title,
            "next_total_req": total_req,
            "next_mode_req": mode_req,
            "total_left": 0,
            "left_4l": 0,
            "left_5l": 0,
            "left_6l": 0,
        }

    next_rank = rank + 1
    next_total_req, next_mode_req, next_title = WORDYAN_RANKS[next_rank]
    return {
        "rank": rank,
        "title": title,
        "is_max": False,
        "next_rank": next_rank,
        "next_title": next_title,
        "next_total_req": next_total_req,
        "next_mode_req": next_mode_req,
        "total_left": max(0, next_total_req - total_points),
        "left_4l": max(0, next_mode_req - points_4l),
        "left_5l": max(0, next_mode_req - points_5l),
        "left_6l": max(0, next_mode_req - points_6l),
    }


wordyan_engine = WordyanEngine()
