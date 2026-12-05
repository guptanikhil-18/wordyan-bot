"""
keyboards/chainword_kb.py
-------------------------
Inline keyboards exclusively for the ChainWord multiplayer group game.
"""

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def get_chain_mode_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔥 Classic", callback_data="chain_mode_classic"),
                InlineKeyboardButton(text="📏 Elimination", callback_data="chain_mode_elimination"),
            ],
            [
                InlineKeyboardButton(text="🚫 Banned Letter", callback_data="chain_mode_banned"),
                InlineKeyboardButton(text="🎯 Required Letter", callback_data="chain_mode_required"),
            ],
            [
                InlineKeyboardButton(text="⚡ Chaos Mode", callback_data="chain_mode_chaos"),
            ],
            [
                InlineKeyboardButton(text="❌ Cancel", callback_data="chain_mode_cancel"),
            ],
        ]
    )


_CHAIN_MODE_TITLES = {
    "classic": "Classic",
    "elimination": "Elimination",
    "banned": "Banned Letter",
    "required": "Required Letter",
    "chaos": "Chaos Mode",
}


def get_chain_lobby_kb(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Join", callback_data=f"chain_join_{chat_id}"),
                InlineKeyboardButton(text="🚀 Start Now", callback_data=f"chain_start_{chat_id}"),
            ],
            [
                InlineKeyboardButton(text="❌ Cancel", callback_data=f"chain_cancel_{chat_id}"),
            ],
        ]
    )


def get_chain_end_kb(mode: str) -> InlineKeyboardMarkup:
    mode_title = _CHAIN_MODE_TITLES.get(mode, mode.title())
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"🔄 Play Again ({mode_title})",
                    callback_data=f"chain_replay_{mode}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🎛 All Modes (/chain)",
                    callback_data="chain_all_modes",
                ),
            ],
        ]
    )
