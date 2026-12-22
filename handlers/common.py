"""
handlers/common.py
------------------
Unified hub, help, tabbed /profile (/me), tabbed /leaderboard (/lb),
smart /cancel, and group join/leave tracker for WORDYAN.
Wordyan and Abacus stats/leaderboards remain completely separate.
"""

import asyncio
import html
import logging
from aiogram import Router, F
from aiogram.enums import ChatType
from aiogram.filters import Command, ChatMemberUpdatedFilter, IS_MEMBER, IS_NOT_MEMBER
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, ChatMemberUpdated

from config import PRIMARY_OWNER_ID
from game_settings import (
    ABACUS_MAX_PLAYER_LEVEL,
    START_HUB_TEXT,
    WORDYAN_LEADERBOARD_LIMIT,
    ABACUS_LEADERBOARD_LIMIT,
)
from database.common_repo import (
    find_user_by_target,
    register_chat,
    unregister_chat,
    is_admin_or_owner,
)
from database.wordyan_repo import (
    get_wordyan_profile,
    get_wordyan_leaderboard,
    get_wordyan_global_rank,
)
from database.abacus_repo import (
    get_or_create_player,
    get_abacus_leaderboard,
    get_abacus_rank,
)
from handlers.wordyan.engine import wordyan_engine, get_wordyan_rank_progress
from handlers.abacus.game_manager import abacus_game_manager
from handlers.abacus.multiplayer_mgr import abacus_mp_manager
from handlers.chainword.engine import chain_engine
from handlers.abacus.player_system import (
    calculate_abacus_level,
    get_abacus_badge,
    get_abacus_level_progress,
)
from keyboards.common_kb import (
    get_start_hub_kb,
    get_back_to_hub_kb,
    get_help_kb,
    get_commands_directory_kb,
    get_commands_category_kb,
    get_profile_tabs_kb,
    get_leaderboard_kb,
)
from keyboards.wordyan_kb import get_wordyan_length_kb
from keyboards.abacus_kb import get_abacus_mode_kb
from middlewares.access import guard_maintenance
from utils.telegram_helpers import safe_answer, safe_callback_answer, safe_edit_text
from utils.ttl_cache import (
    wordyan_profile_cache,
    abacus_profile_cache,
    user_lookup_cache,
    wordyan_lb_cache,
    abacus_lb_cache,
    seen_chat_cache,
)
from utils.ui_theme import (
    esc,
    format_abacus_leaderboard,
    format_abacus_profile,
    format_error,
    format_game_feedback,
    format_identity_lines,
    format_notice,
    format_wordyan_leaderboard,
    format_wordyan_profile,
)

logger = logging.getLogger(__name__)
common_router = Router(name="common")


# ==============================================================================
# PROFILE BUILDERS (Separate Wordyan & Abacus Cards)
# ==============================================================================

async def _get_cached_user_lookup(target: str):
    key = target.strip().lower()
    cached = user_lookup_cache.get(key)
    if cached is not None:
        return cached
    found = await find_user_by_target(target)
    if found is not None:
        user_lookup_cache.set(key, found)
    return found


async def _get_cached_wordyan_profile_data(user_id: int):
    cached = wordyan_profile_cache.get(user_id)
    if cached is not None:
        return cached
    profile, global_rank = await asyncio.gather(
        get_wordyan_profile(user_id),
        get_wordyan_global_rank(user_id),
    )
    wordyan_profile_cache.set(user_id, (profile, global_rank))
    return profile, global_rank


async def _get_cached_abacus_profile_data(user_id: int, username: str | None):
    cached = abacus_profile_cache.get(user_id)
    if cached is not None:
        return cached
    player, rank = await asyncio.gather(
        get_or_create_player(user_id, username),
        get_abacus_rank(user_id),
    )
    abacus_profile_cache.set(user_id, (player, rank))
    return player, rank


def _format_wordyan_profile_text(
    profile,
    global_rank: int,
    display_name: str,
    user_id: int | None = None,
    username: str | None = None,
) -> str:
    if not profile:
        id_block = "\n".join(format_identity_lines(display_name, username=username, user_id=user_id))
        return (
            f"🟣 <b>WORDYAN PROFILE</b>\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"{id_block}\n\n"
            f"<i>No Wordyan games played yet.</i>\n"
            f"Start playing with <code>/new4</code>, <code>/new5</code>, <code>/new6</code> or <code>/st</code>!"
        )

    first_name = (profile.get("first_name") or "").strip()
    prof_uname = (profile.get("username") or "").strip().lstrip("@")
    resolved_uname = prof_uname or ((username or "").strip().lstrip("@") or None)
    if first_name and first_name not in ("-", "@-"):
        header_name = first_name
    else:
        header_name = display_name

    modes = profile["modes"]
    m4 = modes.get(4, {})
    m5 = modes.get(5, {})
    m6 = modes.get(6, {})

    p4, w4 = int(m4.get("points", 0)), int(m4.get("wins", 0))
    p5, w5 = int(m5.get("points", 0)), int(m5.get("wins", 0))
    p6, w6 = int(m6.get("points", 0)), int(m6.get("wins", 0))

    mode_sum = p4 + p5 + p6
    total_points = mode_sum if mode_sum > 0 else int(profile.get("total_score", 0))

    prog = get_wordyan_rank_progress(total_points, p4, p5, p6)
    return format_wordyan_profile(
        header_name=header_name,
        global_rank=global_rank,
        prog=prog,
        total_points=total_points,
        p4=p4,
        w4=w4,
        p5=p5,
        w5=w5,
        p6=p6,
        w6=w6,
        username=resolved_uname,
        user_id=user_id,
        streak=int(profile.get("wordyan_streak") or 0),
        best_streak=int(profile.get("wordyan_longest_streak") or 0),
    )


def _format_abacus_profile_text(
    player,
    rank: int,
    display_name: str,
    user_id: int | None = None,
    username: str | None = None,
) -> str:
    level, badge, next_xp, xp_needed = get_abacus_level_progress(player["total_xp"])
    is_max = level >= ABACUS_MAX_PLAYER_LEVEL
    next_badge = None if is_max else get_abacus_badge(level + 1)

    mp_played = player.get("mp_played", 0)
    mp_wins = player.get("mp_wins", 0)
    win_rate = f"{(mp_wins / mp_played * 100):.1f}%" if mp_played > 0 else "0.0%"
    resolved_uid = user_id if user_id is not None else player.get("user_id")
    raw_player_uname = (player.get("username") or "").strip().lstrip("@")
    if raw_player_uname.startswith("User_") and raw_player_uname[5:].isdigit():
        raw_player_uname = ""
    resolved_uname = (username or "").strip().lstrip("@") or raw_player_uname or None

    return format_abacus_profile(
        safe_name=display_name,
        rank=rank,
        badge=badge,
        level=level,
        total_xp=int(player["total_xp"]),
        next_xp=int(next_xp),
        xp_needed=int(xp_needed),
        correct_answers=int(player["correct_answers"]),
        mp_played=int(mp_played),
        mp_wins=int(mp_wins),
        win_rate=win_rate,
        username=resolved_uname,
        user_id=resolved_uid,
        next_badge=next_badge,
        is_max=is_max,
        streak=int(player.get("abacus_streak") or 0),
        best_streak=int(player.get("abacus_longest_streak") or 0),
        full_clears=int(player.get("full_clears") or 0),
    )


async def build_wordyan_profile_text(
    user_id: int,
    display_name: str,
    username: str | None = None,
) -> str:
    profile, global_rank = await _get_cached_wordyan_profile_data(user_id)
    return _format_wordyan_profile_text(profile, global_rank, display_name, user_id=user_id, username=username)


async def build_abacus_profile_text(user_id: int, username: str | None, display_name: str) -> str:
    player, rank = await _get_cached_abacus_profile_data(user_id, username)
    return _format_abacus_profile_text(player, rank, display_name, user_id=user_id, username=username)


# ==============================================================================
# LEADERBOARD BUILDERS (Separate Wordyan & Abacus Boards)
# ==============================================================================

async def build_wordyan_lb_text(
    period: str,
    length_tag: str,
    viewer_id: int | None = None,
) -> str:
    cache_key = (period, length_tag)
    rows = wordyan_lb_cache.get(cache_key)
    if rows is None:
        len_filter = int(length_tag) if length_tag.isdigit() else None
        rows = await get_wordyan_leaderboard(period, len_filter, limit=WORDYAN_LEADERBOARD_LIMIT)
        wordyan_lb_cache.set(cache_key, rows)

    viewer_rank: int | None = None
    viewer_xp: int | None = None
    if viewer_id is not None:
        for idx, r in enumerate(rows, start=1):
            if r.get("user_id") == viewer_id:
                viewer_rank = idx
                viewer_xp = int(r.get("score", 0))
                break
        if viewer_rank is None:
            try:
                viewer_rank = await get_wordyan_global_rank(viewer_id)
            except Exception:
                viewer_rank = None

    title_time = {
        "daily": "DAILY",
        "weekly": "WEEKLY",
        "monthly": "MONTHLY",
        "lifetime": "ALL TIME",
    }.get(period, "DAILY")

    mode_title = f"{length_tag}L" if length_tag.isdigit() else "OVERALL"
    return format_wordyan_leaderboard(
        title_time=title_time,
        mode_title=mode_title,
        rows=rows,
        viewer_rank=viewer_rank,
        viewer_xp=viewer_xp,
    )


async def build_abacus_lb_text(viewer_id: int | None = None) -> str:
    rows = abacus_lb_cache.get("abacus")
    if rows is None:
        rows = await get_abacus_leaderboard(limit=ABACUS_LEADERBOARD_LIMIT)
        abacus_lb_cache.set("abacus", rows)

    viewer_rank: int | None = None
    viewer_xp: int | None = None
    if viewer_id is not None:
        for idx, r in enumerate(rows, start=1):
            if r.get("user_id") == viewer_id:
                viewer_rank = idx
                viewer_xp = int(r.get("total_xp", 0))
                break
        if viewer_rank is None:
            try:
                viewer_rank = await get_abacus_rank(viewer_id)
            except Exception:
                viewer_rank = None

    return format_abacus_leaderboard(
        rows=rows,
        calc_level_fn=calculate_abacus_level,
        get_badge_fn=get_abacus_badge,
        viewer_rank=viewer_rank,
        viewer_xp=viewer_xp,
    )


# ==============================================================================
# /start, /help, /commands (INTERACTIVE DIRECTORY), AND HUB CALLBACKS
# ==============================================================================

COMMANDS_DIRECTORY_TEXT: str = (
    "📖 <b>WORDYAN COMMAND DIRECTORY</b>\n"
    "━━━━━━━━━━━━━━━━━━━━\n\n"
    "Select a category below to view commands and descriptions:"
)

_CATEGORY_TEXTS = {
    "wordyan": (
        "🔤 <b>WORDYAN COMMANDS (Word Guess)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "• <code>/st</code> — Choose word length (4L, 5L, or 6L) and start\n"
        "• <code>/new4</code> — Start a 4-letter Wordyan game directly\n"
        "• <code>/new5</code> — Start a 5-letter Wordyan game directly\n"
        "• <code>/new6</code> — Start a 6-letter Wordyan game directly\n"
        "• <code>/cancelword</code> — Cancel your active Wordyan game"
    ),
    "abacus": (
        "🧮 <b>ABACUS COMMANDS (Speed Math — Groups)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "• <code>/game</code> — Start Abacus Solo Classic (Q1–Q30) immediately\n"
        "• <code>/room</code> — Create a multiplayer Battle Royale lobby\n"
        "• <code>/leaveroom</code> — Leave the current Battle Royale room\n"
        "• <code>/cancelroom</code> — Cancel the Battle Royale room (host/admin)\n"
        "• <code>/cancelabacus</code> — Cancel active Solo Classic game"
    ),
    "chainword": (
        "🔗 <b>CHAINWORD COMMANDS (Multiplayer — Groups)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "• <code>/chain</code> — Choose a mode (Classic, Elimination, Banned, Required, Chaos) &amp; open lobby\n"
        "• <code>/join</code> — Join an open ChainWord lobby\n"
        "• <code>/flee</code> — Leave lobby or forfeit active ChainWord match\n"
        "• <code>/cancelchain</code> — Cancel active ChainWord lobby or match\n"
        "• <code>/chainstats</code> — View your standalone ChainWord stats (or reply / <code>@user</code>)"
    ),
    "stats": (
        "📊 <b>STATS &amp; RANKS COMMANDS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "• <code>/profile</code> or <code>/me</code> — View your stats, rank &amp; progress\n"
        "• <code>/profile @user</code> (or reply) — Inspect another player's profile\n"
        "• <code>/leaderboard</code> or <code>/lb</code> — View Daily, Weekly, Monthly &amp; Lifetime rankings"
    ),
    "general": (
        "⚙️ <b>GENERAL COMMANDS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "• <code>/start</code> — Open the main game hub\n"
        "• <code>/help</code> — View concise game rules &amp; quick-start guide\n"
        "• <code>/commands</code> or <code>/cmds</code> — Open this command directory\n"
        "• <code>/cancel</code> — Cancel any active game in the chat"
    ),
    "admin": (
        "🛡️ <b>ADMIN CONTROLS (DM Only)</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "• <code>/ban &lt;user&gt;</code> | <code>/unban &lt;user&gt;</code> — Block/unblock across all games\n"
        "• <code>/banlist</code> — View all banned users &amp; quick-unban\n"
        "• <code>/playerinfo &lt;user&gt;</code> — View Wordyan, Abacus &amp; ChainWord stats\n"
        "• <code>/groups</code> — View registered arenas &amp; active matches\n"
        "• <code>/activematches</code> | <code>/stopmatch</code> — View or force-stop active games\n"
        "• <code>/setwordxp &lt;user&gt; &lt;4l|5l|6l|all&gt; &lt;pts&gt;</code> — Set Wordyan mode/total points\n"
        "• <code>/addwordxp &lt;user&gt; &lt;4l|5l|6l|all&gt; &lt;pts&gt;</code> — Add/subtract Wordyan mode points\n"
        "• <code>/setxp &lt;word|abacus&gt;</code> | <code>/addxp</code> | <code>/setabacusxp</code> | <code>/addabacusxp</code>\n"
        "• <code>/setstats &lt;user&gt;</code> — Interactive Wordyan &amp; Abacus stats editor\n"
        "• <code>/setchainstats &lt;user&gt;</code> — Interactive ChainWord stats editor\n"
        "• <code>/resetstats &lt;word|4l|5l|6l|abacus|all&gt; &lt;user&gt;</code> — Reset stats\n"
        "• <code>/addword &lt;word&gt;</code> | <code>/delword &lt;word&gt;</code> — Manage Wordyan dictionary\n"
        "• <code>/addchainword &lt;word&gt;</code> | <code>/delchainword &lt;word&gt;</code> — Manage ChainWord dictionary"
    ),
    "owner": (
        "👑 <b>OWNER CONSOLE (DM Only)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "• <code>/owner</code> — Open the Owner &amp; Admin manual\n"
        "• <code>/addadmin &lt;user&gt;</code> — Grant sub-admin privileges\n"
        "• <code>/removeadmin &lt;user&gt;</code> — Revoke sub-admin privileges\n"
        "• <code>/admins</code> — View configured Owners &amp; sub-admins\n"
        "• <code>/groups</code> — View registered arenas &amp; active matches\n"
        "• <code>/botstats</code> — View combined system &amp; database metrics\n"
        "• <code>/maintenance</code> — Toggle maintenance mode\n"
        "• <code>/broadcast</code> — Send message or reply-copy to all saved chats"
    ),
}

CONCISE_HELP_TEXT: str = (
    "📖 <b>WORDYAN GUIDE &amp; QUICK START</b>\n"
    "━━━━━━━━━━━━━━━━━━━━\n\n"
    "🔤 <b>1. WORDYAN (Word Guess — DM or Group)</b>\n"
    "• Start with <code>/st</code> or directly via <code>/new4</code>, <code>/new5</code>, <code>/new6</code>.\n"
    "• Guess the secret word within <b>30 tries</b>:\n"
    "  🟢 Exact spot  •  🟡 Wrong spot  •  ⚫ Not in word\n"
    "• Score points across <b>4L, 5L &amp; 6L</b> to climb the 8-tier Wordyan Ranks!\n\n"
    "🧮 <b>2. ABACUS (Speed Math — Groups)</b>\n"
    "• <code>/game</code> — Start <b>Solo Classic</b> (Q1–Q30 speed race) immediately.\n"
    "• <code>/room</code> — Host a multiplayer <b>Battle Royale</b> lobby.\n"
    "• Fastest exact integer answer wins XP!\n\n"
    "🔗 <b>3. CHAINWORD (Word Chain — Groups)</b>\n"
    "• <code>/chain</code> — Host a match (Classic, Elimination, Banned, Required, or Chaos).\n"
    "• <code>/join</code> to enter, <code>/flee</code> to leave, and <code>/chainstats</code> for stats.\n\n"
    "📊 <b>4. PROFILES, RANKINGS &amp; COMMANDS</b>\n"
    "• <code>/profile</code> (<code>/me</code>)  •  <code>/leaderboard</code> (<code>/lb</code>)  •  <code>/cancel</code>\n"
    "• Use <code>/commands</code> (or tap below) to browse all commands by category."
)


@common_router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(START_HUB_TEXT, reply_markup=get_start_hub_kb(), parse_mode="HTML")


@common_router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(CONCISE_HELP_TEXT, reply_markup=get_help_kb(), parse_mode="HTML")


@common_router.message(Command("commands", "cmds"))
async def cmd_commands(message: Message) -> None:
    is_admin = bool(message.from_user and await is_admin_or_owner(message.from_user.id))
    await message.answer(
        COMMANDS_DIRECTORY_TEXT,
        reply_markup=get_commands_directory_kb(is_admin=is_admin),
        parse_mode="HTML",
    )


@common_router.callback_query(F.data == "cmds_menu")
async def on_commands_menu(callback: CallbackQuery) -> None:
    asyncio.create_task(safe_callback_answer(callback))
    is_admin = bool(callback.from_user and await is_admin_or_owner(callback.from_user.id))
    await safe_edit_text(
        callback.message,
        COMMANDS_DIRECTORY_TEXT,
        reply_markup=get_commands_directory_kb(is_admin=is_admin),
        parse_mode="HTML",
    )


@common_router.callback_query(F.data.startswith("cmds_cat_"))
async def on_commands_category(callback: CallbackQuery) -> None:
    asyncio.create_task(safe_callback_answer(callback))
    cat = callback.data.removeprefix("cmds_cat_")
    if cat in ("admin", "owner"):
        if not callback.from_user or not await is_admin_or_owner(callback.from_user.id):
            return

    text = _CATEGORY_TEXTS.get(cat)
    if not text:
        return

    await safe_edit_text(
        callback.message,
        text,
        reply_markup=get_commands_category_kb(),
        parse_mode="HTML",
    )


@common_router.callback_query(F.data == "cmds_close")
async def on_commands_close(callback: CallbackQuery) -> None:
    asyncio.create_task(safe_callback_answer(callback))
    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            await safe_edit_text(callback.message, "📖 Command directory closed.", reply_markup=None, parse_mode="HTML")


@common_router.callback_query(F.data.startswith("hub_"))
async def on_hub_callback(callback: CallbackQuery) -> None:
    action = callback.data
    if action in ("hub_wordyan", "hub_abacus") and await guard_maintenance(callback):
        return
    asyncio.create_task(safe_callback_answer(callback))

    if action == "hub_home":
        await safe_edit_text(callback.message, START_HUB_TEXT, reply_markup=get_start_hub_kb(), parse_mode="HTML")

    elif action == "hub_help":
        await safe_edit_text(
            callback.message,
            CONCISE_HELP_TEXT,
            reply_markup=get_help_kb(include_back_hub=True),
            parse_mode="HTML",
        )

    elif action == "hub_wordyan":
        await safe_edit_text(
            callback.message,
            "🔤 <b>WORDYAN — Select Word Length:</b>",
            reply_markup=get_wordyan_length_kb(),
            parse_mode="HTML",
        )

    elif action == "hub_abacus":
        if callback.message.chat.type == ChatType.PRIVATE:
            await safe_edit_text(
                callback.message,
                "🧮 <b>ABACUS (Speed Math)</b>\n\n"
                "Abacus is a group game! Add me to any group and run <code>/game</code> or <code>/room</code> to play.",
                reply_markup=get_back_to_hub_kb(),
                parse_mode="HTML",
            )
        else:
            await safe_edit_text(
                callback.message,
                "🧮 <b>SELECT ABACUS MODE</b>\nChoose a mode to play in this group:",
                reply_markup=get_abacus_mode_kb(),
                parse_mode="HTML",
            )

    elif action == "hub_profile":
        u = callback.from_user
        display_name = u.first_name or f"User_{u.id}"
        text = await build_wordyan_profile_text(u.id, display_name, username=u.username)
        await safe_edit_text(
            callback.message,
            text,
            reply_markup=get_profile_tabs_kb(u.id, "word"),
            parse_mode="HTML",
        )

    elif action == "hub_lb":
        uid = callback.from_user.id if callback.from_user else None
        text = await build_wordyan_lb_text("daily", "all", viewer_id=uid)
        await safe_edit_text(
            callback.message,
            text,
            reply_markup=get_leaderboard_kb("word", "daily", "all"),
            parse_mode="HTML",
        )


# ==============================================================================
# /profile (/me) & TAB CALLBACKS
# ==============================================================================

@common_router.message(Command("profile", "me"))
async def cmd_profile(message: Message) -> None:
    parts = message.text.split(maxsplit=1) if message.text else []
    arg = parts[1].strip() if len(parts) > 1 else None

    if message.reply_to_message and message.reply_to_message.from_user:
        replied = message.reply_to_message.from_user
        target_id = replied.id
        target_username = replied.username
        display_name = replied.first_name or (f"@{replied.username}" if replied.username else f"User_{target_id}")
    elif arg:
        found = await find_user_by_target(arg)
        if not found:
            await safe_answer(
                message,
                format_error("NOT FOUND", "User was not found in the database.", icon="❌", subject=arg),
            )
            return
        target_id = found["user_id"]
        target_username = found.get("username")
        display_name = found.get("first_name") or (f"@{target_username}" if target_username else f"User_{target_id}")
    else:
        caller = message.from_user
        target_id = caller.id
        target_username = caller.username
        display_name = caller.first_name or (f"@{caller.username}" if caller.username else f"User_{target_id}")

    # Default view: Wordyan tab; user can switch to Abacus tab anytime
    text = await build_wordyan_profile_text(target_id, display_name, username=target_username)
    await message.answer(
        text,
        reply_markup=get_profile_tabs_kb(target_id, "word"),
        parse_mode="HTML",
    )


@common_router.callback_query(F.data.startswith("prof_"))
async def on_profile_tab(callback: CallbackQuery) -> None:
    asyncio.create_task(safe_callback_answer(callback))
    parts = callback.data.split("_")
    tab = parts[1]
    target_id = int(parts[2])

    if tab == "word":
        found, (profile, global_rank) = await asyncio.gather(
            _get_cached_user_lookup(str(target_id)),
            _get_cached_wordyan_profile_data(target_id),
        )
        username = found.get("username") if found else None
        first_name = found.get("first_name") if found else None
        display_name = first_name or (f"@{username}" if username else f"User_{target_id}")
        text = _format_wordyan_profile_text(profile, global_rank, display_name, user_id=target_id, username=username)
    else:
        found, (player, rank) = await asyncio.gather(
            _get_cached_user_lookup(str(target_id)),
            _get_cached_abacus_profile_data(target_id, None),
        )
        username = found.get("username") if found else None
        first_name = found.get("first_name") if found else None
        display_name = first_name or (f"@{username}" if username else f"User_{target_id}")
        text = _format_abacus_profile_text(player, rank, display_name, user_id=target_id, username=username)

    await safe_edit_text(
        callback.message,
        text,
        reply_markup=get_profile_tabs_kb(target_id, tab),
        parse_mode="HTML",
    )


# ==============================================================================
# /leaderboard (/lb) & TAB CALLBACKS
# ==============================================================================

@common_router.message(Command("leaderboard", "lb"))
async def cmd_leaderboard(message: Message) -> None:
    uid = message.from_user.id if message.from_user else None
    text = await build_wordyan_lb_text("daily", "all", viewer_id=uid)
    await message.answer(
        text,
        reply_markup=get_leaderboard_kb("word", "daily", "all"),
        parse_mode="HTML",
    )


@common_router.callback_query(F.data.startswith("lb_"))
async def on_leaderboard_switch(callback: CallbackQuery) -> None:
    asyncio.create_task(safe_callback_answer(callback))
    data = callback.data
    uid = callback.from_user.id if callback.from_user else None

    if data == "lb_abacus":
        text = await build_abacus_lb_text(viewer_id=uid)
        await safe_edit_text(
            callback.message,
            text,
            reply_markup=get_leaderboard_kb("abacus"),
            parse_mode="HTML",
        )
        return

    # Format: lb_word_<len>_<period>
    parts = data.split("_")
    length_tag = parts[2]
    period = parts[3]

    text = await build_wordyan_lb_text(period, length_tag, viewer_id=uid)
    await safe_edit_text(
        callback.message,
        text,
        reply_markup=get_leaderboard_kb("word", period, length_tag),
        parse_mode="HTML",
    )


# ==============================================================================
# UNIFIED /cancel (Stops any active game or admin editor in the chat)
# ==============================================================================

async def _is_group_or_bot_admin(message: Message, user_id: int) -> bool:
    if await is_admin_or_owner(user_id):
        return True
    if message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        try:
            member = await message.bot.get_chat_member(message.chat.id, user_id)
            return member.status in ("creator", "administrator")
        except Exception:
            return False
    return False


@common_router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return

    current_state = await state.get_state()
    if current_state and current_state.startswith(("AdminSetStatStates:", "AdminSetChainStatStates:")):
        await state.clear()
        await safe_answer(message, format_game_feedback("🛑", "CANCELLED", "Admin stat editor cancelled."))
        return

    chat_id = message.chat.id
    user_id = message.from_user.id
    is_privileged: bool | None = None

    async def _privileged() -> bool:
        nonlocal is_privileged
        if is_privileged is None:
            is_privileged = await _is_group_or_bot_admin(message, user_id)
        return is_privileged

    cancelled = []
    denied_games = []

    # 1. Wordyan (starter's session, or any active session in group for admins)
    if wordyan_engine.cancel_session(chat_id, user_id):
        cancelled.append("Wordyan")
    elif wordyan_engine.has_active_chat_session(chat_id):
        if await _privileged():
            wordyan_engine.cancel_chat_sessions(chat_id)
            cancelled.append("Wordyan")
        else:
            denied_games.append("Wordyan")

    # 2. Abacus Solo Classic
    if abacus_game_manager.has_active_round(chat_id):
        solo_session = abacus_game_manager.sessions.get(chat_id)
        starter_id = solo_session.starter_id if solo_session else None
        if starter_id is None or starter_id == user_id or await _privileged():
            await abacus_game_manager.cancel_round(chat_id)
            cancelled.append("Abacus Solo Classic")
        else:
            denied_games.append("Abacus Solo Classic")

    # 3. Abacus Battle Royale
    room = abacus_mp_manager.get_room(chat_id)
    if room:
        if room.host_id == user_id or await _privileged():
            lobby_msg_id = room.lobby_message_id if not room.is_started else None
            abacus_mp_manager.cleanup_room(chat_id)
            if lobby_msg_id:
                try:
                    await message.bot.edit_message_reply_markup(
                        chat_id=chat_id,
                        message_id=lobby_msg_id,
                        reply_markup=None,
                    )
                except Exception:
                    pass
            cancelled.append("Abacus Battle Royale")
        else:
            denied_games.append("Abacus Battle Royale")

    # 4. ChainWord
    chain_match = chain_engine.get_match(chat_id)
    if chain_match and chain_match.is_active:
        if chain_match.host_id == user_id or await _privileged():
            chain_lobby_msg_id = None
            async with chain_match.lock:
                if chain_match.is_active:
                    chain_lobby_msg_id = chain_match.lobby_message_id if chain_match.is_lobby else None
                    chain_engine.cleanup_match(chat_id)
            if chain_lobby_msg_id:
                try:
                    await message.bot.edit_message_reply_markup(
                        chat_id=chat_id,
                        message_id=chain_lobby_msg_id,
                        reply_markup=None,
                    )
                except Exception:
                    pass
            cancelled.append("ChainWord")
        else:
            denied_games.append("ChainWord")

    if cancelled:
        await state.clear()
        await safe_answer(
            message,
            format_game_feedback("🛑", "CANCELLED", f"Stopped: <b>{esc(' & '.join(cancelled))}</b>."),
        )
    elif denied_games:
        await safe_answer(
            message,
            format_error(
                "ACCESS DENIED",
                f"Only the host/starter or an admin can cancel <b>{esc(', '.join(denied_games))}</b>.",
            ),
        )
    elif current_state:
        await state.clear()
        await safe_answer(message, format_game_feedback("🛑", "CANCELLED", "Active prompt cancelled."))
    else:
        await safe_answer(
            message,
            format_notice("NO ACTIVE GAME", "There is no active game running in this chat.", icon="ℹ️"),
        )


# ==============================================================================
# GROUP JOIN / LEAVE TRACKER
# ==============================================================================

@common_router.my_chat_member(ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER))
async def on_bot_added_to_group(event: ChatMemberUpdated) -> None:
    chat = event.chat
    await register_chat(
        chat.id,
        str(chat.type),
        title=chat.title,
        username=chat.username,
    )
    seen_chat_cache.set(chat.id, (str(chat.type), chat.title, chat.username))

    # Post welcome card in the group
    try:
        await event.bot.send_message(
            chat_id=chat.id,
            text=(
                "🎮 <b>WORDYAN ENGINE IS LIVE!</b>\n"
                "━━━━━━━━━━━━━━━━\n"
                "<blockquote>Thanks for adding <b>WORDYAN</b> to this arena!\n\n"
                "🔤 <b>Wordyan:</b> <code>/st</code> • <code>/new4</code> • <code>/new5</code> • <code>/new6</code>\n"
                "🧮 <b>Abacus:</b> <code>/game</code> • <code>/room</code>\n"
                "🔗 <b>ChainWord:</b> <code>/chain</code> • <code>/join</code>\n"
                "📊 <b>Stats &amp; Guide:</b> <code>/profile</code> • <code>/leaderboard</code> • <code>/help</code></blockquote>"
            ),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.warning(f"Could not send group welcome card to {chat.id}: {e}")

    if PRIMARY_OWNER_ID:
        if chat.username:
            link_line = f"https://t.me/{html.escape(chat.username)}"
        else:
            try:
                invite = await event.bot.export_chat_invite_link(chat.id)
                link_line = html.escape(invite) if invite else "🔒 Private Arena"
            except Exception:
                link_line = "🔒 Private Arena"

        adder = event.from_user
        if adder:
            adder_name = html.escape(adder.first_name or "Unknown")
            adder_uname = f"@{html.escape(adder.username)}" if adder.username else "<i>No username</i>"
            adder_block = (
                f"👤 <b>Added By:</b> {adder_name} ({adder_uname}) • <code>{adder.id}</code>"
            )
        else:
            adder_block = "👤 <b>Added By:</b> <i>Unknown</i>"

        creator_line = "<i>Unknown / Hidden</i>"
        try:
            admins = await event.bot.get_chat_administrators(chat.id)
            for member in admins:
                if member.status == "creator":
                    cu = member.user
                    c_name = html.escape(cu.first_name or "Creator")
                    c_uname = f"@{html.escape(cu.username)}" if cu.username else "<i>No username</i>"
                    creator_line = f"{c_name} ({c_uname}) • <code>{cu.id}</code>"
                    break
        except Exception:
            pass

        try:
            await event.bot.send_message(
                chat_id=PRIMARY_OWNER_ID,
                text=(
                    f"➕ <b>BOT ADDED TO ARENA</b>\n"
                    f"━━━━━━━━━━━━━━━━\n"
                    f"<blockquote>🏟 <b>Group:</b> <code>{html.escape(chat.title or 'Group')}</code>\n"
                    f"🆔 <b>Group ID:</b> <code>{chat.id}</code>\n"
                    f"🔗 <b>Link:</b> {link_line}\n"
                    f"{adder_block}\n"
                    f"👑 <b>Group Creator:</b> {creator_line}</blockquote>"
                ),
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
        except Exception as e:
            logger.warning(f"Could not send join alert: {e}")


@common_router.my_chat_member(ChatMemberUpdatedFilter(IS_MEMBER >> IS_NOT_MEMBER))
async def on_bot_removed_from_group(event: ChatMemberUpdated) -> None:
    chat = event.chat
    seen_chat_cache.delete(chat.id)
    await unregister_chat(chat.id)
    if PRIMARY_OWNER_ID:
        remover = event.from_user
        if remover:
            r_name = html.escape(remover.first_name or "Unknown")
            r_uname = f"@{html.escape(remover.username)}" if remover.username else "<i>No username</i>"
            remover_line = f"\n👤 <b>Removed By:</b> {r_name} ({r_uname}) • <code>{remover.id}</code>"
        else:
            remover_line = ""
        try:
            await event.bot.send_message(
                chat_id=PRIMARY_OWNER_ID,
                text=(
                    f"➖ <b>BOT REMOVED FROM ARENA</b>\n"
                    f"━━━━━━━━━━━━━━━━\n"
                    f"<blockquote>🏟 <b>Group:</b> <code>{html.escape(chat.title or 'Group')}</code>\n"
                    f"🆔 <b>Group ID:</b> <code>{chat.id}</code>\n"
                    f"📌 <b>Status:</b> 🔴 Deactivated{remover_line}</blockquote>"
                ),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning(f"Could not send leave alert: {e}")
