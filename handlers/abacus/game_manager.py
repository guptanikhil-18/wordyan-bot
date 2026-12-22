"""
handlers/abacus/game_manager.py
-------------------------------
Manages Abacus Solo Classic group sessions and round timers.
"""

import asyncio
from dataclasses import dataclass
from typing import Dict, Optional, Callable, Awaitable


@dataclass
class ActiveRound:
    round_id: int
    question_level: int
    question: str
    correct_answer: int
    message_id: int
    task: Optional[asyncio.Task] = None
    is_resolved: bool = False


class GroupSession:
    def __init__(self, chat_id: int):
        self.chat_id: int = chat_id
        self.current_level: int = 1
        self.starter_id: Optional[int] = None
        self.in_progress: bool = False
        self.is_clean_full_run: bool = True
        self.active_round: Optional[ActiveRound] = None
        self.lock: asyncio.Lock = asyncio.Lock()


class AbacusGameManager:
    def __init__(self):
        self.sessions: Dict[int, GroupSession] = {}

    def get_session(self, chat_id: int) -> GroupSession:
        if chat_id not in self.sessions:
            self.sessions[chat_id] = GroupSession(chat_id)
        return self.sessions[chat_id]

    def has_active_round(self, chat_id: int) -> bool:
        session = self.sessions.get(chat_id)
        return bool(
            session
            and (session.in_progress or (session.active_round and not session.active_round.is_resolved))
        )

    async def end_session(self, chat_id: int) -> None:
        if chat_id in self.sessions:
            session = self.sessions[chat_id]
            session.in_progress = False
            current_task = asyncio.current_task()
            if session.active_round and session.active_round.task:
                if session.active_round.task != current_task:
                    session.active_round.task.cancel()
            session.active_round = None
            del self.sessions[chat_id]

    async def cancel_round(self, chat_id: int) -> bool:
        """Cancels an active Solo Classic round and cleans up its timer."""
        if not self.has_active_round(chat_id):
            return False
        await self.end_session(chat_id)
        return True

    async def start_timer(
        self,
        chat_id: int,
        round_id: int,
        duration: int,
        on_timeout: Callable[[int, int], Awaitable[None]],
    ) -> None:
        try:
            await asyncio.sleep(duration)
            await on_timeout(chat_id, round_id)
        except asyncio.CancelledError:
            pass


abacus_game_manager = AbacusGameManager()
