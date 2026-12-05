"""
keyboards/abacus_kb.py
----------------------
Inline keyboards exclusively for Abacus (Solo Classic & Battle Royale).
"""

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from game_settings import (
    BTN_ABACUS_CLASSIC,
    BTN_ABACUS_ROOM,
    BTN_ABACUS_START_AGAIN,
)


def get_abacus_mode_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=BTN_ABACUS_CLASSIC, callback_data="mode_classic"),
                InlineKeyboardButton(text=BTN_ABACUS_ROOM, callback_data="mode_room"),
            ]
        ]
    )


def get_abacus_restart_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⚡ Next Question (/game)", callback_data="start_game")],
            [InlineKeyboardButton(text="🏆 Battle Royale (/room)", callback_data="abacus_room")],
        ]
    )


def get_room_lobby_kb(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ Join Room", callback_data=f"mp_join_{chat_id}")],
            [InlineKeyboardButton(text="🚪 Leave Room", callback_data=f"mp_leave_{chat_id}")],
            [InlineKeyboardButton(text="🚀 Start Game (Host)", callback_data=f"mp_start_{chat_id}")],
            [InlineKeyboardButton(text="🛑 Cancel Room", callback_data=f"mp_cancel_{chat_id}")],
        ]
    )


def get_mp_restart_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔄 Rehost Arena (/room)", callback_data="mp_rehost")]]
    )
