"""
keyboards/common_kb.py
----------------------
Inline keyboards for the unified WORDYAN hub, tabbed /profile, and tabbed /leaderboard.
"""

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from game_settings import (
    BTN_PLAY_WORDYAN,
    BTN_PLAY_ABACUS,
    BTN_PROFILE,
    BTN_LEADERBOARD,
    BTN_HELP,
    BTN_BACK_HUB,
    BTN_TAB_WORDYAN,
    BTN_TAB_ABACUS,
)


from utils.ui_theme import build_pagination_row


def get_start_hub_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=BTN_PLAY_WORDYAN, callback_data="hub_wordyan"),
            ],
            [
                InlineKeyboardButton(text=BTN_PLAY_ABACUS, callback_data="hub_abacus"),
                InlineKeyboardButton(text=BTN_PROFILE, callback_data="hub_profile"),
            ],
            [
                InlineKeyboardButton(text=BTN_LEADERBOARD, callback_data="hub_lb"),
                InlineKeyboardButton(text=BTN_HELP, callback_data="hub_help"),
            ],
        ]
    )


def get_back_to_hub_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=BTN_BACK_HUB, callback_data="hub_home")]]
    )


def get_help_kb(include_back_hub: bool = False) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="📖 Command Directory", callback_data="cmds_menu")]]
    if include_back_hub:
        rows.append([InlineKeyboardButton(text=BTN_BACK_HUB, callback_data="hub_home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_commands_directory_kb(is_admin: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="🔤 Wordyan", callback_data="cmds_cat_wordyan"),
            InlineKeyboardButton(text="🧮 Abacus", callback_data="cmds_cat_abacus"),
        ],
        [
            InlineKeyboardButton(text="🔗 ChainWord", callback_data="cmds_cat_chainword"),
            InlineKeyboardButton(text="📊 Stats & Ranks", callback_data="cmds_cat_stats"),
        ],
        [
            InlineKeyboardButton(text="⚙️ General", callback_data="cmds_cat_general"),
        ],
    ]
    if is_admin:
        rows.append(
            [
                InlineKeyboardButton(text="🛡️ Admin Controls", callback_data="cmds_cat_admin"),
                InlineKeyboardButton(text="👑 Owner Console", callback_data="cmds_cat_owner"),
            ]
        )
    rows.append([InlineKeyboardButton(text="❌ Close", callback_data="cmds_close")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_commands_category_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ Back", callback_data="cmds_menu"),
                InlineKeyboardButton(text="❌ Close", callback_data="cmds_close"),
            ]
        ]
    )


def get_profile_tabs_kb(target_user_id: int, active_tab: str) -> InlineKeyboardMarkup:
    """Builds separate Wordyan / Abacus profile switcher buttons."""
    w_label = f"{BTN_TAB_WORDYAN} ✅" if active_tab == "word" else BTN_TAB_WORDYAN
    a_label = f"{BTN_TAB_ABACUS} ✅" if active_tab == "abacus" else BTN_TAB_ABACUS
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=w_label, callback_data=f"prof_word_{target_user_id}"),
                InlineKeyboardButton(text=a_label, callback_data=f"prof_abacus_{target_user_id}"),
            ]
        ]
    )


def get_leaderboard_kb(
    game: str,
    current_period: str = "daily",
    current_len: str = "all",
    page: int = 1,
    total_pages: int = 1,
) -> InlineKeyboardMarkup:
    """
    Builds compact leaderboard keyboard rows:
    - [Wordyan ✅] [Abacus]
    - [Daily] [Weekly] [Monthly] [All-Time] (Wordyan)
    - [4L] [5L] [6L] [All ✅] (Wordyan)
    - [◀ Prev] [Page X/Y] [Next ▶] (when total_pages > 1)
    """
    game_row = [
        InlineKeyboardButton(
            text=f"{BTN_TAB_WORDYAN} ✅" if game == "word" else BTN_TAB_WORDYAN,
            callback_data=f"lb_word_{current_len}_{current_period}",
        ),
        InlineKeyboardButton(
            text=f"{BTN_TAB_ABACUS} ✅" if game == "abacus" else BTN_TAB_ABACUS,
            callback_data="lb_abacus",
        ),
    ]

    if game == "abacus":
        rows = [game_row]
        if total_pages > 1:
            rows.append(build_pagination_row("lb_abacus_page", page, total_pages))
        return InlineKeyboardMarkup(inline_keyboard=rows)

    row_time = [
        InlineKeyboardButton(
            text="Daily" + (" ✅" if current_period == "daily" else ""),
            callback_data=f"lb_word_{current_len}_daily",
        ),
        InlineKeyboardButton(
            text="Weekly" + (" ✅" if current_period == "weekly" else ""),
            callback_data=f"lb_word_{current_len}_weekly",
        ),
        InlineKeyboardButton(
            text="Monthly" + (" ✅" if current_period == "monthly" else ""),
            callback_data=f"lb_word_{current_len}_monthly",
        ),
        InlineKeyboardButton(
            text="All-Time" + (" ✅" if current_period == "lifetime" else ""),
            callback_data=f"lb_word_{current_len}_lifetime",
        ),
    ]
    row_modes = [
        InlineKeyboardButton(
            text="4L" + (" ✅" if current_len == "4" else ""),
            callback_data=f"lb_word_4_{current_period}",
        ),
        InlineKeyboardButton(
            text="5L" + (" ✅" if current_len == "5" else ""),
            callback_data=f"lb_word_5_{current_period}",
        ),
        InlineKeyboardButton(
            text="6L" + (" ✅" if current_len == "6" else ""),
            callback_data=f"lb_word_6_{current_period}",
        ),
        InlineKeyboardButton(
            text="All" + (" ✅" if current_len == "all" else ""),
            callback_data=f"lb_word_all_{current_period}",
        ),
    ]

    rows = [game_row, row_time, row_modes]
    if total_pages > 1:
        rows.append(build_pagination_row("lb_word_page", page, total_pages, extra=f"{current_len}_{current_period}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)
