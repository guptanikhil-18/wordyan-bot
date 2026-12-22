"""
middlewares/access.py
---------------------
Unified access-control middleware for WORDYAN:
1. Auto-registers chats (for /broadcast) and users (for ban/profile lookup).
2. Enforces the unified ban system (banned users are blocked from both games).
3. Enforces the unified maintenance mode for non-admin users.
"""

import asyncio
import html
import logging
from typing import Any, Awaitable, Callable, Dict, Optional
from aiogram import BaseMiddleware, Bot
from aiogram.enums import ChatType
from aiogram.types import TelegramObject, Message, CallbackQuery

from config import PRIMARY_OWNER_ID
from database.common_repo import (
    upsert_bot_user,
    is_user_banned,
    is_admin_or_owner,
    register_chat,
    get_maintenance_mode,
    set_maintenance_mode,
)
from game_settings import BANNED_MESSAGE, MAINTENANCE_MESSAGE
from utils.telegram_helpers import safe_callback_answer
from utils.ttl_cache import seen_chat_cache, seen_user_cache

logger = logging.getLogger(__name__)

# Cached in-memory maintenance flag (synced with PostgreSQL on startup & toggle)
_MAINTENANCE_CACHE: bool = False

# Commands and callback prefixes blocked during maintenance for non-admins
_GAME_COMMANDS = {"/new", "/new4", "/new5", "/new6", "/st", "/game", "/room", "/chain", "/join"}
_GAME_CALLBACK_PREFIXES = ("len_", "mode_", "start_game", "mp_", "hub_wordyan", "hub_abacus", "chain_")


async def load_maintenance_state() -> bool:
    """Loads persisted maintenance state from PostgreSQL at bot startup."""
    global _MAINTENANCE_CACHE
    _MAINTENANCE_CACHE = await get_maintenance_mode()
    return _MAINTENANCE_CACHE


async def toggle_maintenance_state() -> bool:
    """Toggles maintenance mode and persists it to PostgreSQL."""
    global _MAINTENANCE_CACHE
    _MAINTENANCE_CACHE = not _MAINTENANCE_CACHE
    await set_maintenance_mode(_MAINTENANCE_CACHE)
    return _MAINTENANCE_CACHE


def is_maintenance_enabled() -> bool:
    return _MAINTENANCE_CACHE


def is_maintenance_mode() -> bool:
    return _MAINTENANCE_CACHE


async def is_blocked_by_maintenance(user_id: Optional[int]) -> bool:
    """Returns True when maintenance mode is active and the user is not an admin/owner."""
    if not _MAINTENANCE_CACHE:
        return False
    if user_id is None:
        return True
    return not await is_admin_or_owner(user_id)


async def guard_maintenance(event: Message | CallbackQuery) -> bool:
    """
    Checks maintenance mode inside game-start handlers.
    Returns True (and notifies the user) if blocked, False if allowed.
    """
    user = getattr(event, "from_user", None)
    if not await is_blocked_by_maintenance(user.id if user else None):
        return False

    if isinstance(event, CallbackQuery):
        await safe_callback_answer(event, "🚧 WORDYAN is under maintenance!", show_alert=True)
    elif isinstance(event, Message):
        await event.answer(MAINTENANCE_MESSAGE, parse_mode="HTML")
    return True


async def _bg_register_chat(
    chat_id: int,
    chat_type: str,
    title: Optional[str] = None,
    username: Optional[str] = None,
) -> None:
    try:
        await register_chat(chat_id, chat_type, title=title, username=username)
    except Exception as exc:
        seen_chat_cache.delete(chat_id)
        logger.warning("Background chat registration failed for %s: %s", chat_id, exc)


async def _bg_register_user(
    user_id: int,
    first_name: Optional[str],
    username: Optional[str],
    bot: Optional[Bot],
    notify_owner_on_new: bool,
) -> None:
    try:
        is_new = await upsert_bot_user(user_id, first_name, username)
    except Exception as exc:
        seen_user_cache.delete(user_id)
        logger.warning("Background user registration failed for %s: %s", user_id, exc)
        return

    if is_new and notify_owner_on_new and bot and PRIMARY_OWNER_ID:
        uname_line = f"<code>@{html.escape(username)}</code>" if username else "<i>No username</i>"
        try:
            await bot.send_message(
                chat_id=PRIMARY_OWNER_ID,
                text=(
                    f"🆕 <b>NEW USER REGISTERED</b>\n"
                    f"━━━━━━━━━━━━━━━━\n"
                    f"<blockquote>• <b>Name:</b> <code>{html.escape(first_name or 'User')}</code>\n"
                    f"• <b>Username:</b> {uname_line}\n"
                    f"• <b>User ID:</b> <code>{user_id}</code></blockquote>"
                ),
                parse_mode="HTML",
            )
        except Exception as exc:
            logger.warning("Could not send new-user DM alert for %s: %s", user_id, exc)


class AccessControlMiddleware(BaseMiddleware):
    """Runs before every Message and CallbackQuery handler."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        chat = None
        if isinstance(event, Message):
            chat = event.chat
        elif isinstance(event, CallbackQuery) and event.message:
            chat = event.message.chat

        bot = data.get("bot") or getattr(event, "bot", None)
        is_dm_start = (
            isinstance(event, Message)
            and event.chat.type == ChatType.PRIVATE
            and bool(event.text)
            and event.text.strip().split()[0].split("@")[0].lower() == "/start"
        )

        # Background-friendly passive registration (cached with TTLCache)
        if chat:
            chat_key = (str(chat.type), getattr(chat, "title", None), getattr(chat, "username", None))
            if seen_chat_cache.get(chat.id) != chat_key:
                seen_chat_cache.set(chat.id, chat_key)
                asyncio.create_task(_bg_register_chat(chat.id, *chat_key))

        if user and not user.is_bot:
            identity = (user.first_name, user.username)
            if seen_user_cache.get(user.id) != identity:
                seen_user_cache.set(user.id, identity)
                asyncio.create_task(
                    _bg_register_user(
                        user.id,
                        user.first_name,
                        user.username,
                        bot,
                        is_dm_start,
                    )
                )

        # 1. Unified Ban Check
        if user and await is_user_banned(user.id):
            if isinstance(event, CallbackQuery):
                await event.answer("⛔ You are banned from WORDYAN.", show_alert=True)
                return None
            if isinstance(event, Message) and event.text and event.text.startswith("/"):
                await event.answer(BANNED_MESSAGE, parse_mode="HTML")
                return None
            return None

        # 2. Unified Maintenance Check
        if _MAINTENANCE_CACHE and user:
            is_blocked_cmd = False
            if isinstance(event, Message) and event.text:
                cmd = event.text.strip().split()[0].split("@")[0].lower()
                if cmd in _GAME_COMMANDS:
                    is_blocked_cmd = True
            elif isinstance(event, CallbackQuery) and event.data:
                if event.data.startswith(_GAME_CALLBACK_PREFIXES):
                    is_blocked_cmd = True

            if is_blocked_cmd and not await is_admin_or_owner(user.id):
                if isinstance(event, CallbackQuery):
                    await event.answer("🚧 WORDYAN is under maintenance!", show_alert=True)
                elif isinstance(event, Message):
                    await event.answer(MAINTENANCE_MESSAGE, parse_mode="HTML")
                return None

        return await handler(event, data)
