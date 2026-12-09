"""
keyboards/wordyan_kb.py
-----------------------
Inline keyboards exclusively for Wordyan.
"""

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def get_wordyan_length_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🟣 5 Letters (Classic)", callback_data="len_5"),
            ],
            [
                InlineKeyboardButton(text="4 Letters", callback_data="len_4"),
                InlineKeyboardButton(text="6 Letters", callback_data="len_6"),
            ],
            [
                InlineKeyboardButton(text="✖️ Cancel", callback_data="len_cancel"),
            ],
        ]
    )


def get_wordyan_end_kb(length: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"🔄 Play {length}-Letter Again",
                    callback_data=f"new_{length}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🎛 Change Length (/st)",
                    callback_data="wordyan_st",
                ),
            ],
        ]
    )
