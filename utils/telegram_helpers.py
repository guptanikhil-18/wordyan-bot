"""
utils/telegram_helpers.py
-------------------------
Safe wrappers for Telegram callback answers and message edits so stale
buttons or unchanged messages never raise unhandled TelegramBadRequest errors.
"""

from typing import Optional
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, ReactionTypeEmoji


async def safe_callback_answer(
    callback: CallbackQuery,
    text: Optional[str] = None,
    show_alert: bool = False,
) -> None:
    """Answers a callback query while ignoring expired/stale query errors."""
    try:
        await callback.answer(text=text, show_alert=show_alert)
    except TelegramBadRequest:
        pass


async def safe_edit_text(
    message: Optional[Message],
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: Optional[str] = "HTML",
) -> None:
    """Edits message text while ignoring 'message is not modified' and stale edit errors."""
    if not message:
        return
    try:
        await message.edit_text(text=text, reply_markup=reply_markup, parse_mode=parse_mode)
    except TelegramBadRequest:
        pass


async def safe_edit_reply_markup(
    message: Optional[Message],
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> None:
    """Edits reply markup while ignoring 'message is not modified' errors."""
    if not message:
        return
    try:
        await message.edit_reply_markup(reply_markup=reply_markup)
    except TelegramBadRequest:
        pass


async def safe_reply(
    message: Optional[Message],
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: Optional[str] = "HTML",
) -> Optional[Message]:
    """Safely replies to a message with HTML parse_mode, falling back to answer if reply target is gone."""
    if not message:
        return None
    try:
        return await message.reply(text=text, reply_markup=reply_markup, parse_mode=parse_mode)
    except TelegramBadRequest:
        try:
            return await message.answer(text=text, reply_markup=reply_markup, parse_mode=parse_mode)
        except TelegramBadRequest:
            return None


async def safe_answer(
    message: Optional[Message],
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: Optional[str] = "HTML",
) -> Optional[Message]:
    """Safely sends an answer message with HTML parse_mode."""
    if not message:
        return None
    try:
        return await message.answer(text=text, reply_markup=reply_markup, parse_mode=parse_mode)
    except TelegramBadRequest:
        return None


async def react_winner(
    bot: Optional[Bot],
    chat_id: int,
    message_id: int,
    emoji: str = "🎉",
) -> None:
    """Safely adds a celebration emoji reaction to a winning message."""
    if not bot or not message_id:
        return
    try:
        await bot.set_message_reaction(
            chat_id=chat_id,
            message_id=message_id,
            reaction=[ReactionTypeEmoji(emoji=emoji)],
            is_big=True,
        )
    except Exception:
        pass
