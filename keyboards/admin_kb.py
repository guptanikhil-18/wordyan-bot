"""
keyboards/admin_kb.py
---------------------
Inline keyboards for the admin interactive /setstats and /setchainstats dashboards.
"""

from typing import Any, Dict, List, Sequence
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from utils.ui_theme import build_pagination_row


def get_admin_panel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚫 Banlist", callback_data="banlist_open")],
        ]
    )


def get_banlist_kb(
    rows: Sequence[Dict[str, Any]],
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    keyboard: List[List[InlineKeyboardButton]] = []
    pair: List[InlineKeyboardButton] = []
    for r in rows:
        uid = r["user_id"]
        label = f"@{r['username']}" if r.get("username") else (r.get("first_name") or str(uid))
        short_label = (label[:12] + "…") if len(label) > 13 else label
        pair.append(
            InlineKeyboardButton(
                text=f"✅ Unban {short_label}",
                callback_data=f"banlist_unban_{uid}_{page}",
            )
        )
        if len(pair) == 2:
            keyboard.append(pair)
            pair = []
    if pair:
        keyboard.append(pair)

    if total_pages > 1:
        keyboard.append(build_pagination_row("banlist_page", page, total_pages))

    keyboard.append([
        InlineKeyboardButton(text="🔄 Refresh", callback_data=f"banlist_page_{page}"),
        InlineKeyboardButton(text="❌ Close", callback_data="banlist_close"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_setstats_main_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Edit Single Stat", callback_data=f"astat_single_{target_id}")],
            [InlineKeyboardButton(text="📝 Set All Stats (Wizard)", callback_data=f"astat_wizmenu_{target_id}")],
            [InlineKeyboardButton(text="⚠️ Reset All Stats", callback_data=f"astat_resetask_{target_id}")],
            [InlineKeyboardButton(text="🚫 Banlist", callback_data="banlist_open")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data="astat_cancel")],
        ]
    )


def get_setstats_single_grid_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="4L Points", callback_data=f"astat_ed_{target_id}_p4"),
                InlineKeyboardButton(text="4L Wins", callback_data=f"astat_ed_{target_id}_w4"),
            ],
            [
                InlineKeyboardButton(text="5L Points", callback_data=f"astat_ed_{target_id}_p5"),
                InlineKeyboardButton(text="5L Wins", callback_data=f"astat_ed_{target_id}_w5"),
            ],
            [
                InlineKeyboardButton(text="6L Points", callback_data=f"astat_ed_{target_id}_p6"),
                InlineKeyboardButton(text="6L Wins", callback_data=f"astat_ed_{target_id}_w6"),
            ],
            [
                InlineKeyboardButton(text="Wordyan Played", callback_data=f"astat_ed_{target_id}_wgames"),
                InlineKeyboardButton(text="Abacus XP", callback_data=f"astat_ed_{target_id}_axp"),
            ],
            [
                InlineKeyboardButton(text="Abacus Solves", callback_data=f"astat_ed_{target_id}_asolves"),
                InlineKeyboardButton(text="Abacus Played", callback_data=f"astat_ed_{target_id}_aplayed"),
            ],
            [
                InlineKeyboardButton(text="Abacus BR Wins", callback_data=f"astat_ed_{target_id}_awins"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"astat_home_{target_id}"),
            ],
        ]
    )


def get_setstats_reset_confirm_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Confirm Reset", callback_data=f"astat_resetdo_{target_id}"),
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"astat_home_{target_id}"),
            ]
        ]
    )


def get_setstats_wizard_menu_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔤 Wordyan Wizard", callback_data=f"astat_wiz_{target_id}_word"),
                InlineKeyboardButton(text="🧮 Abacus Wizard", callback_data=f"astat_wiz_{target_id}_abacus"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"astat_home_{target_id}"),
                InlineKeyboardButton(text="❌ Cancel", callback_data="astat_cancel"),
            ],
        ]
    )


def get_setstats_prompt_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"astat_home_{target_id}"),
                InlineKeyboardButton(text="❌ Cancel", callback_data="astat_cancel"),
            ]
        ]
    )


def get_setstats_wizard_step_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⏭️ Skip (Keep Current)", callback_data=f"astat_wizskip_{target_id}"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"astat_home_{target_id}"),
                InlineKeyboardButton(text="❌ Cancel", callback_data="astat_cancel"),
            ],
        ]
    )


# ==============================================================================
# CHAINWORD INTERACTIVE STATS EDITOR (/setchainstats)
# ==============================================================================

def get_setchainstats_main_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Edit Single Stat", callback_data=f"acstat_single_{target_id}")],
            [InlineKeyboardButton(text="📝 Set All Stats (Wizard)", callback_data=f"acstat_wiz_{target_id}")],
            [InlineKeyboardButton(text="⚠️ Reset ChainWord Stats", callback_data=f"acstat_resetask_{target_id}")],
            [InlineKeyboardButton(text="🚫 Banlist", callback_data="banlist_open")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data="acstat_cancel")],
        ]
    )


def get_setchainstats_single_grid_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Classic Played", callback_data=f"acstat_ed_{target_id}_classic_played"),
                InlineKeyboardButton(text="Classic Wins", callback_data=f"acstat_ed_{target_id}_classic_wins"),
            ],
            [
                InlineKeyboardButton(text="Elim Played", callback_data=f"acstat_ed_{target_id}_elim_played"),
                InlineKeyboardButton(text="Elim Wins", callback_data=f"acstat_ed_{target_id}_elim_wins"),
            ],
            [
                InlineKeyboardButton(text="Banned Played", callback_data=f"acstat_ed_{target_id}_banned_played"),
                InlineKeyboardButton(text="Banned Wins", callback_data=f"acstat_ed_{target_id}_banned_wins"),
            ],
            [
                InlineKeyboardButton(text="Required Played", callback_data=f"acstat_ed_{target_id}_required_played"),
                InlineKeyboardButton(text="Required Wins", callback_data=f"acstat_ed_{target_id}_required_wins"),
            ],
            [
                InlineKeyboardButton(text="Chaos Played", callback_data=f"acstat_ed_{target_id}_chaos_played"),
                InlineKeyboardButton(text="Chaos Wins", callback_data=f"acstat_ed_{target_id}_chaos_wins"),
            ],
            [
                InlineKeyboardButton(text="Words Played", callback_data=f"acstat_ed_{target_id}_words_played"),
                InlineKeyboardButton(text="Longest Word", callback_data=f"acstat_ed_{target_id}_longest_word"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"acstat_home_{target_id}"),
            ],
        ]
    )


def get_setchainstats_reset_confirm_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Confirm Reset", callback_data=f"acstat_resetdo_{target_id}"),
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"acstat_home_{target_id}"),
            ]
        ]
    )


def get_setchainstats_prompt_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"acstat_home_{target_id}"),
                InlineKeyboardButton(text="❌ Cancel", callback_data="acstat_cancel"),
            ]
        ]
    )


def get_setchainstats_wizard_step_kb(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⏭️ Skip (Keep Current)", callback_data=f"acstat_wizskip_{target_id}"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Back", callback_data=f"acstat_home_{target_id}"),
                InlineKeyboardButton(text="❌ Cancel", callback_data="acstat_cancel"),
            ],
        ]
    )


def get_transfer_confirm_kb(old_uid: int, new_uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Confirm Transfer",
                    callback_data=f"xfer_confirm_{old_uid}_{new_uid}",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel",
                    callback_data=f"xfer_cancel_{old_uid}_{new_uid}",
                ),
            ],
        ]
    )
