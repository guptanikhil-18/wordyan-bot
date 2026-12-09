"""
utils/chat_lock.py
------------------
Global per-chat game lock and availability checker.
Guarantees only one game (Wordyan, Abacus Solo, Abacus Battle Royale, or ChainWord)
can run at a time in any group chat.
"""

import asyncio
from typing import Dict, Optional, Tuple

_chat_start_locks: Dict[int, asyncio.Lock] = {}


def get_chat_start_lock(chat_id: int) -> asyncio.Lock:
    """Returns the per-chat asyncio.Lock used to serialize game start operations."""
    lock = _chat_start_locks.get(chat_id)
    if lock is None:
        lock = asyncio.Lock()
        _chat_start_locks[chat_id] = lock
    return lock


def get_active_chat_game(chat_id: int) -> Optional[str]:
    """Returns the human-readable name of the currently active game in chat_id, or None."""
    from handlers.wordyan.engine import wordyan_engine
    from handlers.abacus.game_manager import abacus_game_manager
    from handlers.abacus.multiplayer_mgr import abacus_mp_manager
    from handlers.chainword.engine import chain_engine

    if wordyan_engine.has_active_chat_session(chat_id):
        return "Wordyan"

    if abacus_game_manager.has_active_round(chat_id):
        return "Abacus Solo Classic"

    if abacus_mp_manager.get_room(chat_id):
        return "Abacus Battle Royale"

    if chain_engine.has_active_match(chat_id):
        return "ChainWord"

    return None


def check_chat_game_available(chat_id: int) -> Tuple[bool, Optional[str]]:
    """
    Checks whether a new game/lobby can start in chat_id.
    Returns (True, None) if free, or (False, active_game_name) if busy.
    """
    active = get_active_chat_game(chat_id)
    if active:
        return False, active
    return True, None


def format_chat_busy_message(active_game: str) -> str:
    from utils.ui_theme import esc, format_notice

    return format_notice(
        "HOLD ON",
        f"A <code>{esc(active_game)}</code> match is already active in this chat. "
        f"Finish it or use <code>/cancel</code> first.",
    )
