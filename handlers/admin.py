"""
handlers/admin.py
-----------------
Single unified Admin & Owner control system for WORDYAN:
- Owner DM-only: /owner, /addadmin, /removeadmin
- Admin DM-only: /admins, /maintenance, /broadcast, /botstats
- Unified Moderation (DM + Group): /ban, /unban, /playerinfo, /activematches, /stopmatch
- Game-Separated XP & Stat Controls:
    /setxp <word|abacus> <user> <amount>  (+ /setwordxp, /setabacusxp)
    /addxp <word|abacus> <user> <amount>  (+ /addwordxp, /addabacusxp)
    /resetstats <word|abacus|all> <user>
    /setstats abacus <user> <xp> <solves> <played> <wins>
    /setstats word <user> <xp> <score> <games> <wins>
- Wordyan Dictionary: /addword (/wordadd), /delword (/worddel, /wordremove)
"""

import asyncio
from datetime import datetime, timezone
import html
import logging
from typing import Dict, Optional, Tuple, List

from aiogram import Bot, Router, F
from aiogram.enums import ChatType
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, Chat, User

from config import ADMIN_IDS, PRIMARY_OWNER_ID
from game_settings import WORDYAN_VALID_LENGTHS, WORDYAN_MAX_RANK
from states.game_states import AdminSetStatStates, AdminSetChainStatStates
from keyboards.admin_kb import (
    get_admin_panel_kb,
    get_banlist_kb,
    get_setstats_main_kb,
    get_setstats_single_grid_kb,
    get_setstats_reset_confirm_kb,
    get_setstats_wizard_menu_kb,
    get_setstats_prompt_kb,
    get_setstats_wizard_step_kb,
    get_setchainstats_main_kb,
    get_setchainstats_single_grid_kb,
    get_setchainstats_reset_confirm_kb,
    get_setchainstats_prompt_kb,
    get_setchainstats_wizard_step_kb,
    get_transfer_confirm_kb,
)
from utils.telegram_helpers import safe_answer, safe_callback_answer, safe_edit_text
from utils.ttl_cache import invalidate_all_stats_caches
from utils.ui_theme import format_banlist_card, format_error, format_game_feedback, format_success, trunc
from database.common_repo import (
    is_owner,
    is_admin_or_owner,
    add_bot_admin,
    remove_bot_admin,
    get_all_admins,
    get_all_broadcast_chats,
    get_registered_groups,
    get_bot_metrics,
    get_banned_users,
    find_user_by_target,
    set_user_ban,
    is_user_banned,
    next_admin_audit_seq,
    get_transfer_preview,
    transfer_user_stats,
)
from database.wordyan_repo import (
    check_word_exists,
    add_word,
    remove_word,
    get_wordyan_profile,
    adjust_wordyan_mode_points,
    reset_wordyan_stats,
    reset_wordyan_mode_stats,
    set_wordyan_mode_full_stats,
    update_wordyan_single_stat,
)
from database.abacus_repo import (
    get_abacus_player,
    set_abacus_xp,
    add_abacus_xp,
    reset_abacus_stats,
    set_abacus_full_stats,
    update_abacus_single_stat,
)
from database.chainword_repo import (
    get_chainword_stats,
    update_chainword_single_stat,
    set_chainword_full_stats,
    reset_chainword_stats,
)
from middlewares.access import toggle_maintenance_state, is_maintenance_enabled
from handlers.wordyan.engine import wordyan_engine, get_wordyan_rank_progress
from handlers.abacus.player_system import get_abacus_level_progress
from handlers.abacus.game_manager import abacus_game_manager
from handlers.abacus.multiplayer_mgr import abacus_mp_manager
from handlers.chainword import chain_engine, add_chain_word, remove_chain_word

logger = logging.getLogger(__name__)
admin_router = Router(name="admin")
_FALLBACK_AUDIT_SEQ = 0


def _active_games_for_chat(chat_id: int) -> List[str]:
    active: List[str] = []
    if wordyan_engine.has_active_chat_session(chat_id):
        active.append("Wordyan")
    if abacus_game_manager.has_active_round(chat_id):
        active.append("Abacus Solo")
    if abacus_mp_manager.get_room(chat_id):
        active.append("Abacus BR")
    if chain_engine.has_active_match(chat_id):
        active.append("ChainWord")
    return active


async def _bg_send_admin_audit_report(
    bot: Bot,
    actor_id: int,
    actor_name: str,
    actor_username: Optional[str],
    action: str,
    target: Optional[str],
    details: Optional[str],
    chat_id: Optional[int],
    chat_title: Optional[str],
) -> None:
    global _FALLBACK_AUDIT_SEQ
    if not PRIMARY_OWNER_ID:
        return

    try:
        seq = await next_admin_audit_seq()
    except Exception:
        _FALLBACK_AUDIT_SEQ += 1
        seq = _FALLBACK_AUDIT_SEQ

    uname_part = f"@{html.escape(actor_username)}" if actor_username else "<i>No username</i>"
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines = [
        f"🚨 <b>ADMIN ACTIVITY REPORT • #{seq}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"👮 <b>Admin:</b> {html.escape(actor_name)} ({uname_part}) • <code>{actor_id}</code>",
        f"⚡ <b>Action:</b> <code>{html.escape(action)}</code>",
    ]
    if target:
        lines.append(f"🎯 <b>Target:</b> {target}")
    if chat_id is not None:
        scope_label = html.escape(chat_title or ("Bot DM" if chat_id > 0 else "Group"))
        lines.append(f"📍 <b>Scope:</b> {scope_label} (<code>{chat_id}</code>)")
    if details:
        lines.append(f"📝 <b>Details:</b> {details}")
    lines.append(f"🕒 <b>Time:</b> <code>{ts}</code>")

    try:
        await bot.send_message(
            chat_id=PRIMARY_OWNER_ID,
            text="\n".join(lines),
            parse_mode="HTML",
        )
    except Exception as exc:
        logger.warning("Could not send admin audit report #%s: %s", seq, exc)


def _dispatch_admin_audit(
    bot: Optional[Bot],
    actor: Optional[User],
    action: str,
    target: Optional[str] = None,
    details: Optional[str] = None,
    chat: Optional[Chat] = None,
) -> None:
    if not bot or not actor or not PRIMARY_OWNER_ID:
        return
    asyncio.create_task(
        _bg_send_admin_audit_report(
            bot=bot,
            actor_id=actor.id,
            actor_name=actor.first_name or "Admin",
            actor_username=actor.username,
            action=action,
            target=target,
            details=details,
            chat_id=chat.id if chat else None,
            chat_title=chat.title if chat else None,
        )
    )


# ==============================================================================
# PERMISSION & ARGUMENT HELPERS
# ==============================================================================

def _get_args(message: Message) -> List[str]:
    if not message.text:
        return []
    parts = message.text.strip().split()
    return parts[1:] if len(parts) > 1 else []


async def _require_owner_dm(message: Message) -> bool:
    user = message.from_user
    if not user or not is_owner(user.id):
        await safe_answer(
            message,
            format_error("ACCESS DENIED", "Only the Bot Owner can use this command."),
        )
        return False
    if message.chat.type != ChatType.PRIVATE:
        await safe_answer(
            message,
            format_error("ACCESS DENIED", "This command is restricted to bot DM only."),
        )
        return False
    return True


async def _require_admin(message: Message, dm_only: bool = True) -> bool:
    user = message.from_user
    if not user or not await is_admin_or_owner(user.id):
        await safe_answer(
            message,
            format_error("ACCESS DENIED", "Admin permission required."),
        )
        return False
    if dm_only and message.chat.type != ChatType.PRIVATE:
        await safe_answer(
            message,
            format_error("ACCESS DENIED", "This command is restricted to bot DM only."),
        )
        return False
    return True


async def _resolve_target(
    message: Message, raw_arg: Optional[str] = None
) -> Tuple[Optional[int], Optional[str], Optional[str]]:
    """Resolves target user from reply or explicit @username / numeric user_id."""
    if message.reply_to_message and message.reply_to_message.from_user:
        replied = message.reply_to_message.from_user
        return replied.id, replied.username, replied.first_name

    if raw_arg:
        found = await find_user_by_target(raw_arg)
        if found:
            uid = found["user_id"]
            uname = found.get("username")
            fname = found.get("first_name") or uname or f"User_{uid}"
            return uid, uname, fname
        clean = raw_arg.replace("@", "").strip()
        if clean.isdigit():
            return int(clean), None, f"User_{clean}"
        return None, clean, clean

    return None, None, None


# ==============================================================================
# OWNER DM-ONLY COMMANDS
# ==============================================================================

@admin_router.message(Command("owner"), F.chat.type == ChatType.PRIVATE)
async def cmd_owner(message: Message) -> None:
    if not await _require_owner_dm(message):
        return

    text = (
        "👑 <b>WORDYAN OWNER &amp; ADMIN PANEL</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "🔒 <b>Owner Commands (DM Only):</b>\n"
        "• <code>/owner</code> — Open this manual guide\n"
        "• <code>/addadmin &lt;user&gt;</code> — Grant sub-admin privileges\n"
        "• <code>/removeadmin &lt;user&gt;</code> — Revoke sub-admin privileges\n"
        "• <code>/banlist</code> — View &amp; unban banned users\n\n"
        "🛠️ <b>System Controls (DM Only):</b>\n"
        "• <code>/admins</code> — Wordyan admin directory\n"
        "• <code>/groups</code> — Registered arenas &amp; active matches\n"
        "• <code>/botstats</code> — Combined bot &amp; DB metrics\n"
        "• <code>/maintenance</code> — Toggle maintenance mode\n"
        "• <code>/broadcast</code> — Send text or reply-copy to all saved chats\n\n"
        "🛡️ <b>Moderation (DM Only):</b>\n"
        "• <code>/ban &lt;user&gt;</code> | <code>/unban &lt;user&gt;</code> — Block/unblock across all games\n"
        "• <code>/playerinfo &lt;user&gt;</code> — Wordyan, Abacus &amp; ChainWord dashboard\n"
        "• <code>/activematches</code> | <code>/stopmatch</code>\n\n"
        "📊 <b>Game-Separated XP &amp; Stats (DM Only):</b>\n"
        "• <code>/setwordxp &lt;user&gt; &lt;4l|5l|6l|all&gt; &lt;pts&gt;</code>\n"
        "• <code>/addwordxp &lt;user&gt; &lt;4l|5l|6l|all&gt; &lt;pts&gt;</code>\n"
        "• <code>/setabacusxp &lt;user&gt; &lt;xp&gt;</code> | <code>/addabacusxp &lt;user&gt; &lt;xp&gt;</code>\n"
        "• <code>/setxp</code> | <code>/addxp &lt;word|abacus&gt; ...</code>\n"
        "• <code>/resetstats &lt;word|4l|5l|6l|abacus|all&gt; &lt;user&gt;</code>\n"
        "• <code>/setstats &lt;user&gt;</code> — Interactive Wordyan &amp; Abacus stats editor\n"
        "• <code>/setchainstats &lt;user&gt;</code> — Interactive ChainWord stats editor\n\n"
        "🔤 <b>Wordyan &amp; ChainWord Dictionaries (DM Only):</b>\n"
        "• <code>/addword &lt;word&gt;</code> | <code>/delword &lt;word&gt;</code>\n"
        "• <code>/addchainword &lt;word&gt;</code> | <code>/delchainword &lt;word&gt;</code>"
    )
    await safe_answer(message, text, reply_markup=get_admin_panel_kb())


@admin_router.message(Command("addadmin"), F.chat.type == ChatType.PRIVATE)
async def cmd_addadmin(message: Message) -> None:
    if not await _require_owner_dm(message):
        return
    args = _get_args(message)
    target_id, target_user, _ = await _resolve_target(message, args[0] if args else None)
    if not target_id:
        await message.answer("Usage: <code>/addadmin &lt;user_id_or_@username&gt;</code> (or reply to a user)", parse_mode="HTML")
        return

    ok = await add_bot_admin(target_id, target_user, message.from_user.id)
    if ok:
        uname = f"@{html.escape(target_user)}" if target_user else "<i>No username</i>"
        _dispatch_admin_audit(
            message.bot,
            message.from_user,
            "/addadmin",
            target=f"{uname} (<code>{target_id}</code>)",
            details="Granted sub-admin privileges",
            chat=message.chat,
        )
        await message.answer(f"✅ Granted sub-admin privileges to user <code>{target_id}</code>.", parse_mode="HTML")
    else:
        await message.answer("⚠️ User is already an admin or could not be added.")


@admin_router.message(Command("removeadmin"), F.chat.type == ChatType.PRIVATE)
async def cmd_removeadmin(message: Message) -> None:
    if not await _require_owner_dm(message):
        return
    args = _get_args(message)
    target_id, target_user, _ = await _resolve_target(message, args[0] if args else None)
    if not target_id:
        await message.answer("Usage: <code>/removeadmin &lt;user_id_or_@username&gt;</code> (or reply to a user)", parse_mode="HTML")
        return

    ok = await remove_bot_admin(target_id)
    if ok:
        uname = f"@{html.escape(target_user)}" if target_user else "<i>No username</i>"
        _dispatch_admin_audit(
            message.bot,
            message.from_user,
            "/removeadmin",
            target=f"{uname} (<code>{target_id}</code>)",
            details="Revoked sub-admin privileges",
            chat=message.chat,
        )
        await message.answer(f"✅ Revoked admin privileges from user <code>{target_id}</code>.", parse_mode="HTML")
    else:
        await message.answer("❌ User was not found in the admin list.")


# ==============================================================================
# ADMIN DM-ONLY SYSTEM COMMANDS
# ==============================================================================

@admin_router.message(Command("admins"), F.chat.type == ChatType.PRIVATE)
async def cmd_admins(message: Message) -> None:
    if not await _require_admin(message, dm_only=True):
        return

    admins = await get_all_admins()
    owners_lines = [
        f"{idx}. <code>{oid}</code>"
        for idx, oid in enumerate(ADMIN_IDS, start=1)
    ] or ["<i>None configured</i>"]

    sub_lines = [
        f"{idx}. "
        + (f"@{html.escape(a['username'])}" if a.get("username") else "<i>No username</i>")
        + f" • <code>{a['user_id']}</code>"
        for idx, a in enumerate(admins, start=1)
    ] or ["<i>No sub-admins configured.</i>"]

    text = (
        "👑 <b>WORDYAN ADMIN DIRECTORY</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"<blockquote>🔐 <b>Owners ({len(ADMIN_IDS)}):</b>\n"
        + "\n".join(owners_lines)
        + f"\n\n🛡️ <b>Sub-Admins ({len(admins)}):</b>\n"
        + "\n".join(sub_lines)
        + "</blockquote>"
    )
    await message.answer(text, parse_mode="HTML")


@admin_router.message(Command("groups"), F.chat.type == ChatType.PRIVATE)
async def cmd_groups(message: Message) -> None:
    if not await _require_admin(message, dm_only=True):
        return

    groups = await get_registered_groups()
    total_arenas = len(groups)
    active_arenas = sum(1 for g in groups if g.get("is_active", True))
    inactive_arenas = total_arenas - active_arenas

    group_matches: List[Tuple[dict, List[str]]] = []
    total_active_matches = 0
    for g in groups:
        active_list = _active_games_for_chat(int(g["chat_id"]))
        total_active_matches += len(active_list)
        group_matches.append((g, active_list))

    header = (
        "🏟 <b>REGISTERED ARENAS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• <b>Total:</b> <code>{total_arenas}</code>\n"
        f"• <b>Active:</b> <code>{active_arenas}</code> | <b>Inactive:</b> <code>{inactive_arenas}</code>\n"
        f"• <b>Active Matches:</b> <code>{total_active_matches}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )

    if not group_matches:
        await message.answer(f"{header}\n<i>No group arenas registered yet.</i>", parse_mode="HTML")
        return

    entries: List[str] = []
    for idx, (g, active_list) in enumerate(group_matches, start=1):
        cid = int(g["chat_id"])
        title = html.escape(g.get("title") or f"Arena {cid}")
        uname = f" (@{html.escape(g['username'])})" if g.get("username") else ""
        status_txt = "🟢 Active" if g.get("is_active", True) else "🔴 Inactive"
        matches_txt = (
            f"<code>{len(active_list)}</code> ({', '.join(active_list)})"
            if active_list
            else "<code>0</code>"
        )
        entries.append(
            f"{idx}. <b>{title}</b>{uname}\n"
            f"   • ID: <code>{cid}</code> | {status_txt} | Matches: {matches_txt}"
        )

    chunks: List[str] = []
    current_lines: List[str] = [header]
    current_len = len(header)
    for entry in entries:
        addition = f"\n{entry}"
        if current_len + len(addition) > 3800 and len(current_lines) > 1:
            chunks.append("\n".join(current_lines))
            current_lines = [entry]
            current_len = len(entry)
        else:
            current_lines.append(entry)
            current_len += len(addition)
    if current_lines:
        chunks.append("\n".join(current_lines))

    for chunk in chunks:
        await message.answer(chunk, parse_mode="HTML")


@admin_router.message(Command("botstats"), F.chat.type == ChatType.PRIVATE)
async def cmd_botstats(message: Message) -> None:
    if not await _require_admin(message, dm_only=True):
        return

    m = await get_bot_metrics()
    maint = "🚨 ACTIVE" if is_maintenance_enabled() else "🟢 LIVE"

    text = (
        "📊 <b>WORDYAN SYSTEM METRICS</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        "<blockquote>"
        f"• <b>Database:</b> <code>PostgreSQL (Connected)</code>\n"
        f"• <b>Total Bot Users:</b> <code>{m['total_users']:,}</code>\n"
        f"• <b>Banned Users:</b> <code>{m['banned_users']:,}</code>\n"
        f"• <b>Known Chats/Groups:</b> <code>{m['total_chats']:,}</code>\n"
        f"• <b>Maintenance Status:</b> <code>{maint}</code>\n\n"
        "🔤 <b>WORDYAN METRICS:</b>\n"
        f"• <b>Players:</b> <code>{m['wordyan_players']:,}</code>\n"
        f"• <b>Games Played:</b> <code>{m['wordyan_games']:,}</code>\n"
        f"• <b>Dictionary Words:</b> <code>{m['wordyan_words']:,}</code>\n\n"
        "🧮 <b>ABACUS METRICS:</b>\n"
        f"• <b>Players:</b> <code>{m['abacus_players']:,}</code>\n"
        f"• <b>Total Solves:</b> <code>{m['abacus_solves']:,}</code>\n"
        f"• <b>Multiplayer Matches:</b> <code>{m['abacus_mp']:,}</code>"
        "</blockquote>"
    )
    await message.answer(text, parse_mode="HTML")


@admin_router.message(Command("maintenance"), F.chat.type == ChatType.PRIVATE)
async def cmd_maintenance(message: Message) -> None:
    if not await _require_admin(message, dm_only=True):
        return

    enabled = await toggle_maintenance_state()
    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/maintenance",
        details="Activated" if enabled else "Deactivated",
        chat=message.chat,
    )
    if enabled:
        await message.answer(
            "🚧 <b>MAINTENANCE MODE • ACTIVATED</b>\n"
            "━━━━━━━━━━━━━━━━\n"
            "<blockquote>"
            "• <b>Status:</b> 🔴 Maintenance Active\n"
            "• <b>Access:</b> Admins &amp; Owners only\n"
            "• <b>Effect:</b> Players cannot start or join new games until maintenance ends."
            "</blockquote>",
            parse_mode="HTML",
        )
    else:
        await message.answer(
            "🟢 <b>MAINTENANCE MODE • DEACTIVATED</b>\n"
            "━━━━━━━━━━━━━━━━\n"
            "<blockquote>"
            "• <b>Status:</b> 🟢 Live &amp; Operational\n"
            "• <b>Access:</b> Open to all players\n"
            "• <b>Effect:</b> Normal gameplay resumed across all arenas."
            "</blockquote>",
            parse_mode="HTML",
        )


@admin_router.message(Command("broadcast"), F.chat.type == ChatType.PRIVATE)
async def cmd_broadcast(message: Message) -> None:
    if not await _require_admin(message, dm_only=True):
        return

    chats = await get_all_broadcast_chats()
    if not chats:
        await message.answer("❌ No saved chats or groups were found in the database for broadcasting.")
        return

    is_reply = bool(message.reply_to_message)
    args = _get_args(message)
    broadcast_text = " ".join(args) if args else None

    if not is_reply and not broadcast_text:
        await message.answer(
            "Usage:\n1. Reply to any banner/post with <code>/broadcast</code>\n"
            "2. Or send <code>/broadcast &lt;message&gt;</code> directly.",
            parse_mode="HTML",
        )
        return

    status_msg = await message.answer(f"🚀 Broadcasting message to {len(chats)} chats...")
    sent, failed = 0, 0

    for cid in chats:
        try:
            if is_reply:
                await message.bot.copy_message(
                    chat_id=cid,
                    from_chat_id=message.chat.id,
                    message_id=message.reply_to_message.message_id,
                )
            else:
                await message.bot.send_message(chat_id=cid, text=broadcast_text)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            failed += 1

    await status_msg.edit_text(
        f"📢 <b>Broadcast Finished!</b>\n\n✅ Delivered: <code>{sent}</code>\n❌ Failed/Blocked: <code>{failed}</code>",
        parse_mode="HTML",
    )


# ==============================================================================
# UNIFIED MODERATION (/ban, /unban, /playerinfo, /activematches, /stopmatch)
# ==============================================================================

@admin_router.message(Command("ban"), F.chat.type == ChatType.PRIVATE)
async def cmd_ban(message: Message) -> None:
    if not await _require_admin(message):
        return
    args = _get_args(message)
    target_id, target_user, target_name = await _resolve_target(message, args[0] if args else None)
    if not target_id:
        await message.answer("Usage: <code>/ban &lt;user_id_or_@username&gt;</code> (or reply to a user)", parse_mode="HTML")
        return
    if await is_admin_or_owner(target_id):
        await message.answer("⚠️ Admins and Owners cannot be banned.")
        return

    await set_user_ban(target_id, True, first_name=target_name, username=target_user)
    uname = f"@{html.escape(target_user)}" if target_user else html.escape(target_name or f"User_{target_id}")
    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/ban",
        target=f"{uname} (<code>{target_id}</code>)",
        details="Banned across all games",
        chat=message.chat,
    )
    await message.answer(f"🚫 User <code>{target_id}</code> has been banned across all WORDYAN games.", parse_mode="HTML")


@admin_router.message(Command("unban"), F.chat.type == ChatType.PRIVATE)
async def cmd_unban(message: Message) -> None:
    if not await _require_admin(message):
        return
    args = _get_args(message)
    target_id, target_user, target_name = await _resolve_target(message, args[0] if args else None)
    if not target_id:
        await message.answer("Usage: <code>/unban &lt;user_id_or_@username&gt;</code> (or reply to a user)", parse_mode="HTML")
        return

    await set_user_ban(target_id, False, first_name=target_name, username=target_user)
    uname = f"@{html.escape(target_user)}" if target_user else html.escape(target_name or f"User_{target_id}")
    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/unban",
        target=f"{uname} (<code>{target_id}</code>)",
        details="Unbanned across all games",
        chat=message.chat,
    )
    await message.answer(f"✅ User <code>{target_id}</code> has been unbanned.", parse_mode="HTML")


@admin_router.message(Command("playerinfo"), F.chat.type == ChatType.PRIVATE)
async def cmd_playerinfo(message: Message) -> None:
    if not await _require_admin(message):
        return
    args = _get_args(message)
    target_id, target_user, display_name = await _resolve_target(message, args[0] if args else None)
    if not target_id:
        await message.answer("Usage: <code>/playerinfo &lt;user&gt;</code> (or reply to a user).", parse_mode="HTML")
        return

    banned, w_prof, a_prof, c_prof = await asyncio.gather(
        is_user_banned(target_id),
        get_wordyan_profile(target_id),
        get_abacus_player(target_id),
        get_chainword_stats(target_id),
    )

    if not w_prof and not a_prof and not c_prof:
        await message.answer("❌ Player was not found in the database.")
        return

    safe_name = trunc(display_name or f"User_{target_id}", 18)
    clean_t_user = (target_user or "").strip().lstrip("@")
    if clean_t_user.startswith("User_") and clean_t_user[5:].isdigit():
        clean_t_user = ""
    uname_disp = f"<code>{trunc(f'@{clean_t_user}', 18)}</code>" if clean_t_user else "<i>No username</i>"

    body_lines = [
        f"• <b>Name:</b> {safe_name}",
        f"• <b>Username:</b> {uname_disp}",
        f"• <b>User ID:</b> <code>{target_id}</code>",
        f"• <b>Ban Status:</b> <code>{'🚫 BANNED' if banned else '🟢 Active'}</code>",
        "",
    ]

    if w_prof:
        modes = w_prof["modes"]
        p4, w4 = int(modes.get(4, {}).get("points", 0)), int(modes.get(4, {}).get("wins", 0))
        p5, w5 = int(modes.get(5, {}).get("points", 0)), int(modes.get(5, {}).get("wins", 0))
        p6, w6 = int(modes.get(6, {}).get("points", 0)), int(modes.get(6, {}).get("wins", 0))
        mode_sum = p4 + p5 + p6
        w_total = mode_sum if mode_sum > 0 else int(w_prof.get("total_score", 0))
        w_prog = get_wordyan_rank_progress(w_total, p4, p5, p6)
        next_info = (
            "👑 Max Rank Reached"
            if w_prog["is_max"]
            else (
                f"Next: {w_prog['next_title']} "
                f"(Total -{w_prog['total_left']:,} | 4L -{w_prog['left_4l']:,} | "
                f"5L -{w_prog['left_5l']:,} | 6L -{w_prog['left_6l']:,})"
            )
        )
        body_lines.extend([
            "🔤 <b>WORDYAN STATS</b>",
            f"• <b>Rank:</b> Tier {w_prog['rank']}/{WORDYAN_MAX_RANK} — {w_prog['title']}",
            f"• <b>Progress:</b> {next_info}",
            f"• <b>Total Score (XP):</b> <code>{w_total:,}</code>",
            f"• <b>4L:</b> <code>{p4:,}</code> pts • <code>{w4:,}</code> wins",
            f"• <b>5L:</b> <code>{p5:,}</code> pts • <code>{w5:,}</code> wins",
            f"• <b>6L:</b> <code>{p6:,}</code> pts • <code>{w6:,}</code> wins",
            f"• <b>Games / Wins:</b> {w_prof['total_games']} / {w_prof['games_won']}",
            "",
        ])
    else:
        body_lines.extend(["🔤 <b>WORDYAN STATS:</b> <i>No data</i>", ""])

    if a_prof:
        a_xp = a_prof.get("total_xp", 0)
        a_lvl, a_badge, _, a_left = get_abacus_level_progress(a_xp)
        mp_p = a_prof.get("mp_played", 0)
        mp_w = a_prof.get("mp_wins", 0)
        wr = f"{(mp_w / mp_p * 100):.1f}%" if mp_p > 0 else "0.0%"
        body_lines.extend([
            "🧮 <b>ABACUS STATS</b>",
            f"• <b>Level:</b> {a_lvl} ({a_badge})",
            f"• <b>Abacus XP:</b> {a_xp:,} (Next: {a_left:,} left)",
            f"• <b>Classic Solves:</b> {a_prof.get('correct_answers', 0):,}",
            f"• <b>Battle Royale:</b> {mp_w}/{mp_p} wins ({wr})",
            "",
        ])
    else:
        body_lines.extend(["🧮 <b>ABACUS STATS:</b> <i>No data</i>", ""])

    if c_prof:
        cp, cw = int(c_prof["classic_played"]), int(c_prof["classic_wins"])
        ep, ew = int(c_prof["elim_played"]), int(c_prof["elim_wins"])
        bp, bw = int(c_prof["banned_played"]), int(c_prof["banned_wins"])
        rp, rw = int(c_prof["required_played"]), int(c_prof["required_wins"])
        xp, xw = int(c_prof["chaos_played"]), int(c_prof["chaos_wins"])
        c_total = cp + ep + bp + rp + xp
        c_wins = cw + ew + bw + rw + xw
        c_wr = f"{(c_wins / c_total * 100):.1f}%" if c_total > 0 else "0.0%"
        raw_longest = (c_prof.get("longest_word") or "").strip()
        c_longest = trunc(raw_longest, 18) if raw_longest else "—"
        body_lines.extend([
            "🔗 <b>CHAINWORD STATS</b>",
            f"• <b>Matches / Wins:</b> {c_total:,} / {c_wins:,} ({c_wr})",
            f"• <b>Valid Words:</b> {int(c_prof.get('words_played', 0)):,} | <b>Longest:</b> <code>{c_longest}</code>",
            f"• <b>Modes (P|W):</b> Classic {cp}|{cw} • Elim {ep}|{ew} • Banned {bp}|{bw} • Req {rp}|{rw} • Chaos {xp}|{xw}",
        ])
    else:
        body_lines.append("🔗 <b>CHAINWORD STATS:</b> <i>No data</i>")

    card = (
        "👤 <b>PLAYER INFO</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        "<blockquote>" + "\n".join(body_lines) + "</blockquote>"
    )
    await message.answer(card, parse_mode="HTML")


@admin_router.message(Command("activematches"), F.chat.type == ChatType.PRIVATE)
async def cmd_activematches(message: Message) -> None:
    if not await _require_admin(message):
        return

    w_active = [k for k, s in wordyan_engine.sessions.items() if s.is_active]
    a_classic = [cid for cid, s in abacus_game_manager.sessions.items() if s.active_round and not s.active_round.is_resolved]
    a_rooms = [cid for cid in abacus_mp_manager.rooms.keys()]
    c_matches = [cid for cid, m in chain_engine.matches.items() if m.is_active]

    lines = [
        "⚔️ <b>ACTIVE MATCHES</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"• <b>Wordyan Games:</b> <code>{len(w_active)}</code>",
        f"• <b>Abacus Classic:</b> <code>{len(a_classic)}</code>",
    ]
    for cid in a_classic:
        lines.append(f"  └ Classic Chat ID: <code>{cid}</code>")
    lines.append(f"• <b>Abacus Battle Royale Rooms:</b> <code>{len(a_rooms)}</code>")
    for cid in a_rooms:
        lines.append(f"  └ Room Chat ID: <code>{cid}</code>")
    lines.append(f"• <b>ChainWord Lobbies/Matches:</b> <code>{len(c_matches)}</code>")
    for cid in c_matches:
        lines.append(f"  └ ChainWord Chat ID: <code>{cid}</code>")

    await message.answer("\n".join(lines), parse_mode="HTML")


@admin_router.message(Command("stopmatch"), F.chat.type == ChatType.PRIVATE)
async def cmd_stopmatch(message: Message) -> None:
    if not await _require_admin(message):
        return

    chat_id = message.chat.id
    stopped = []

    if abacus_game_manager.has_active_round(chat_id):
        await abacus_game_manager.end_session(chat_id)
        stopped.append("Abacus Classic")

    if abacus_mp_manager.get_room(chat_id):
        abacus_mp_manager.cleanup_room(chat_id)
        stopped.append("Battle Royale Room")

    if chain_engine.has_active_match(chat_id):
        chain_engine.cleanup_match(chat_id)
        stopped.append("ChainWord")

    # Also stop any Wordyan sessions active in this chat
    w_keys = [k for k, s in wordyan_engine.sessions.items() if s.chat_id == chat_id and s.is_active]
    for k in w_keys:
        del wordyan_engine.sessions[k]
    if w_keys:
        stopped.append(f"Wordyan ({len(w_keys)})")

    if not stopped:
        await message.answer("⚠️ No active match is running in this chat.")
        return

    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/stopmatch",
        details=f"Force-stopped: {html.escape(', '.join(stopped))}",
        chat=message.chat,
    )
    await message.answer(f"🛑 Admin stopped: <b>{', '.join(stopped)}</b>.", parse_mode="HTML")


# ==============================================================================
# GAME-SEPARATED XP & STAT CONTROLS
# ==============================================================================

def _parse_word_lengths(token: str) -> Optional[Tuple[int, ...]]:
    clean = token.strip().lower()
    mapping: dict[str, Tuple[int, ...]] = {
        "4": (4,),
        "4l": (4,),
        "5": (5,),
        "5l": (5,),
        "6": (6,),
        "6l": (6,),
        "all": WORDYAN_VALID_LENGTHS,
    }
    return mapping.get(clean)


def _format_wordyan_summary_lines(summary: dict) -> str:
    p4, p5, p6 = summary[4], summary[5], summary[6]
    w4, w5, w6 = summary["w4"], summary["w5"], summary["w6"]
    total = summary["total"]
    prog = get_wordyan_rank_progress(total, p4, p5, p6)
    return (
        f"• <b>4L:</b> <code>{p4:,}</code> pts • <code>{w4:,}</code> wins\n"
        f"• <b>5L:</b> <code>{p5:,}</code> pts • <code>{w5:,}</code> wins\n"
        f"• <b>6L:</b> <code>{p6:,}</code> pts • <code>{w6:,}</code> wins\n"
        f"• <b>Total Score / XP:</b> <code>{total:,}</code>\n"
        f"• <b>Rank:</b> Tier {prog['rank']}/{WORDYAN_MAX_RANK} — {prog['title']}"
    )


async def _handle_word_xp_change(message: Message, args: List[str], is_reply: bool, mode: str) -> None:
    usage = (
        f"Usage: <code>/{mode}wordxp &lt;user&gt; &lt;4l|5l|6l|all&gt; &lt;points&gt;</code>\n"
        f"Reply: <code>/{mode}wordxp &lt;4l|5l|6l|all&gt; &lt;points&gt;</code>"
    )
    target_user: Optional[str] = None
    target_name: Optional[str] = None

    if is_reply:
        replied = message.reply_to_message.from_user
        target_id = replied.id
        target_user = replied.username
        target_name = replied.first_name
        if len(args) == 2 and args[1].lstrip("-").isdigit():
            lengths = _parse_word_lengths(args[0])
            if not lengths:
                await message.answer(usage, parse_mode="HTML")
                return
            scope_label = args[0].upper()
            amount = int(args[1])
        elif len(args) == 1 and args[0].lstrip("-").isdigit():
            lengths = WORDYAN_VALID_LENGTHS
            scope_label = "ALL (4L/5L/6L)"
            amount = int(args[0])
        else:
            await message.answer(usage, parse_mode="HTML")
            return
    else:
        if len(args) == 3 and args[2].lstrip("-").isdigit():
            lengths = _parse_word_lengths(args[1])
            if not lengths:
                await message.answer(usage, parse_mode="HTML")
                return
            scope_label = args[1].upper()
            amount = int(args[2])
        elif len(args) == 2 and args[1].lstrip("-").isdigit():
            lengths = WORDYAN_VALID_LENGTHS
            scope_label = "ALL (4L/5L/6L)"
            amount = int(args[1])
        else:
            await message.answer(usage, parse_mode="HTML")
            return

        target_id, target_user, target_name = await _resolve_target(message, args[0])
        if not target_id:
            await message.answer("❌ User was not found in the database.")
            return

    summary = await adjust_wordyan_mode_points(
        target_id,
        lengths,
        amount,
        mode=mode,
        first_name=target_name,
        username=target_user,
    )
    wordyan_engine.invalidate_cached_stats(target_id)
    invalidate_all_stats_caches(target_id)

    action_line = (
        f"set to <code>{max(0, amount):,}</code>"
        if mode == "set"
        else f"updated by <code>{amount:+}</code>"
    )
    await message.answer(
        f"✅ <b>Wordyan {scope_label} Points</b> for <code>{target_id}</code> {action_line}.\n\n"
        f"{_format_wordyan_summary_lines(summary)}",
        parse_mode="HTML",
    )


async def _handle_xp_change(message: Message, game: Optional[str], mode: str) -> None:
    """Shared handler for /setxp, /addxp, /setwordxp, /setabacusxp, /addwordxp, /addabacusxp."""
    if not await _require_admin(message):
        return

    args = _get_args(message)
    is_reply = bool(message.reply_to_message and message.reply_to_message.from_user)

    if game is None:
        if not args or args[0].lower() not in ("word", "wordyan", "abacus"):
            await message.answer(
                f"Usage:\n"
                f"• <code>/{mode}xp word &lt;user&gt; &lt;4l|5l|6l|all&gt; &lt;points&gt;</code>\n"
                f"• <code>/{mode}xp abacus &lt;user&gt; &lt;amount&gt;</code>",
                parse_mode="HTML",
            )
            return
        game = "word" if args[0].lower() in ("word", "wordyan") else "abacus"
        args = args[1:]

    if game == "word":
        await _handle_word_xp_change(message, args, is_reply, mode)
        return

    if is_reply:
        if len(args) != 1 or not args[0].lstrip("-").isdigit():
            await message.answer(f"Reply usage: <code>/{mode}abacusxp &lt;amount&gt;</code>", parse_mode="HTML")
            return
        target_id = message.reply_to_message.from_user.id
        amount = int(args[0])
    else:
        if len(args) != 2 or not args[1].lstrip("-").isdigit():
            await message.answer(f"Usage: <code>/{mode}xp abacus &lt;user&gt; &lt;amount&gt;</code>", parse_mode="HTML")
            return
        target_id, _, _ = await _resolve_target(message, args[0])
        if not target_id:
            await message.answer("❌ User was not found in the database.")
            return
        amount = int(args[1])

    ok = await (set_abacus_xp(target_id, amount) if mode == "set" else add_abacus_xp(target_id, amount))
    if not ok:
        await message.answer(f"❌ Player <code>{target_id}</code> was not found in the Abacus database.", parse_mode="HTML")
        return
    invalidate_all_stats_caches(target_id)

    if mode == "set":
        await message.answer(f"✅ <b>Abacus XP</b> for <code>{target_id}</code> set to <code>{max(0, amount):,}</code>.", parse_mode="HTML")
    else:
        await message.answer(f"✅ <b>Abacus XP</b> for <code>{target_id}</code> updated by <code>{amount:+}</code>.", parse_mode="HTML")


@admin_router.message(Command("setxp"), F.chat.type == ChatType.PRIVATE)
async def cmd_setxp(message: Message) -> None:
    await _handle_xp_change(message, game=None, mode="set")


@admin_router.message(Command("setwordxp"), F.chat.type == ChatType.PRIVATE)
async def cmd_setwordxp(message: Message) -> None:
    await _handle_xp_change(message, game="word", mode="set")


@admin_router.message(Command("setabacusxp"), F.chat.type == ChatType.PRIVATE)
async def cmd_setabacusxp(message: Message) -> None:
    await _handle_xp_change(message, game="abacus", mode="set")


@admin_router.message(Command("addxp"), F.chat.type == ChatType.PRIVATE)
async def cmd_addxp(message: Message) -> None:
    await _handle_xp_change(message, game=None, mode="add")


@admin_router.message(Command("addwordxp"), F.chat.type == ChatType.PRIVATE)
async def cmd_addwordxp(message: Message) -> None:
    await _handle_xp_change(message, game="word", mode="add")


@admin_router.message(Command("addabacusxp"), F.chat.type == ChatType.PRIVATE)
async def cmd_addabacusxp(message: Message) -> None:
    await _handle_xp_change(message, game="abacus", mode="add")


@admin_router.message(Command("resetstats"), F.chat.type == ChatType.PRIVATE)
async def cmd_resetstats(message: Message) -> None:
    if not await _require_admin(message):
        return

    args = _get_args(message)
    is_reply = bool(message.reply_to_message and message.reply_to_message.from_user)
    usage = "Usage: <code>/resetstats &lt;word|4l|5l|6l|abacus|all&gt; &lt;user&gt;</code> (or reply to a user)"

    if not args or args[0].lower() not in ("word", "wordyan", "4l", "5l", "6l", "abacus", "all"):
        await message.answer(usage, parse_mode="HTML")
        return

    raw_scope = args[0].lower()
    scope = "word" if raw_scope == "wordyan" else raw_scope

    if is_reply:
        target_id = message.reply_to_message.from_user.id
    elif len(args) >= 2:
        target_id, _, _ = await _resolve_target(message, args[1])
    else:
        await message.answer(usage, parse_mode="HTML")
        return

    if not target_id:
        await message.answer("❌ User was not found in the database.")
        return

    if scope in ("4l", "5l", "6l"):
        length = int(scope[0])
        summary = await reset_wordyan_mode_stats(target_id, (length,))
        wordyan_engine.invalidate_cached_stats(target_id)
        invalidate_all_stats_caches(target_id)
        _dispatch_admin_audit(
            message.bot,
            message.from_user,
            "/resetstats",
            target=f"<code>{target_id}</code>",
            details=f"Reset Wordyan {scope.upper()} stats",
            chat=message.chat,
        )
        await message.answer(
            f"🗑️ Reset <b>Wordyan {scope.upper()}</b> stats for player <code>{target_id}</code>.\n\n"
            f"{_format_wordyan_summary_lines(summary)}",
            parse_mode="HTML",
        )
        return

    if scope in ("word", "all"):
        await reset_wordyan_stats(target_id)
        wordyan_engine.invalidate_cached_stats(target_id)
    if scope in ("abacus", "all"):
        await reset_abacus_stats(target_id)
    invalidate_all_stats_caches(target_id)

    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/resetstats",
        target=f"<code>{target_id}</code>",
        details=f"Reset {scope.upper()} stats to 0",
        chat=message.chat,
    )
    await message.answer(
        f"🗑️ Cleanly reset (0) <b>{scope.upper()}</b> stats for player <code>{target_id}</code>.",
        parse_mode="HTML",
    )


_SINGLE_STAT_LABELS = {
    "p4": "4L Points",
    "w4": "4L Wins",
    "p5": "5L Points",
    "w5": "5L Wins",
    "p6": "6L Points",
    "w6": "6L Wins",
    "wgames": "Wordyan Played",
    "axp": "Abacus XP",
    "asolves": "Abacus Solves",
    "aplayed": "Abacus Played",
    "awins": "Abacus BR Wins",
}


async def _load_player_stat_snapshot(
    target_id: int,
    fallback_name: Optional[str] = None,
    fallback_username: Optional[str] = None,
) -> dict:
    found, w_prof, a_prof = await asyncio.gather(
        find_user_by_target(str(target_id)),
        get_wordyan_profile(target_id),
        get_abacus_player(target_id),
    )

    username = (
        (w_prof.get("username") if w_prof else None)
        or (a_prof.get("username") if a_prof else None)
        or (found.get("username") if found else None)
        or fallback_username
    )
    first_name = (
        (w_prof.get("first_name") if w_prof else None)
        or (found.get("first_name") if found else None)
        or fallback_name
    )
    if first_name and username:
        display_name = f"{first_name} (@{username})"
    elif first_name:
        display_name = first_name
    elif username:
        display_name = f"@{username}"
    else:
        display_name = f"User_{target_id}"

    modes = w_prof["modes"] if w_prof else {}
    p4, w4 = int(modes.get(4, {}).get("points", 0)), int(modes.get(4, {}).get("wins", 0))
    p5, w5 = int(modes.get(5, {}).get("points", 0)), int(modes.get(5, {}).get("wins", 0))
    p6, w6 = int(modes.get(6, {}).get("points", 0)), int(modes.get(6, {}).get("wins", 0))
    mode_sum = p4 + p5 + p6
    w_total = mode_sum if mode_sum > 0 else int((w_prof or {}).get("total_score", 0))
    w_games = int((w_prof or {}).get("total_games", 0))
    w_wins = int((w_prof or {}).get("games_won", w4 + w5 + w6))
    w_prog = get_wordyan_rank_progress(w_total, p4, p5, p6)

    axp = int((a_prof or {}).get("total_xp", 0))
    asolves = int((a_prof or {}).get("correct_answers", 0))
    aplayed = int((a_prof or {}).get("mp_played", 0))
    awins = int((a_prof or {}).get("mp_wins", 0))

    return {
        "user_id": target_id,
        "display_name": display_name,
        "first_name": first_name,
        "username": username,
        "p4": p4,
        "w4": w4,
        "p5": p5,
        "w5": w5,
        "p6": p6,
        "w6": w6,
        "w_total": w_total,
        "w_games": w_games,
        "w_wins": w_wins,
        "w_rank": w_prog["rank"],
        "w_title": w_prog["title"],
        "axp": axp,
        "asolves": asolves,
        "aplayed": aplayed,
        "awins": awins,
    }


def _build_setstats_card_text(snap: dict, banner: Optional[str] = None) -> str:
    safe_name = html.escape(snap["display_name"])
    header = f"{banner}\n\n" if banner else ""
    return (
        f"{header}"
        f"🛠️ <b>ADMIN STATS EDITOR</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Player:</b> {safe_name} (<code>{snap['user_id']}</code>)\n\n"
        f"🔤 <b>WORDYAN STATS</b>\n"
        f"• <b>Rank:</b> Tier {snap['w_rank']}/{WORDYAN_MAX_RANK} — {snap['w_title']}\n"
        f"• <b>Total Points:</b> <code>{snap['w_total']:,}</code>\n"
        f"• <b>4L:</b> <code>{snap['p4']:,}</code> pts • <code>{snap['w4']:,}</code> wins\n"
        f"• <b>5L:</b> <code>{snap['p5']:,}</code> pts • <code>{snap['w5']:,}</code> wins\n"
        f"• <b>6L:</b> <code>{snap['p6']:,}</code> pts • <code>{snap['w6']:,}</code> wins\n"
        f"• <b>Total Played:</b> <code>{snap['w_games']:,}</code>\n\n"
        f"🧮 <b>ABACUS STATS</b>\n"
        f"• <b>Total XP:</b> <code>{snap['axp']:,}</code>\n"
        f"• <b>Correct Solves:</b> <code>{snap['asolves']:,}</code>\n"
        f"• <b>Games Played:</b> <code>{snap['aplayed']:,}</code>\n"
        f"• <b>BR Wins:</b> <code>{snap['awins']:,}</code>"
    )


def _format_wizard_step_text(data: dict) -> str:
    steps = data["steps"]
    idx = data["step_idx"]
    _, label, current_val = steps[idx]
    game_label = "🔤 WORDYAN WIZARD" if data["wizard_game"] == "word" else "🧮 ABACUS WIZARD"
    return (
        f"📝 <b>{game_label} — Step {idx + 1}/{len(steps)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Stat: <b>{label}</b>\n"
        f"Current Value: <code>{current_val:,}</code>\n\n"
        f"Send a new integer <code>&gt;= 0</code>, send <code>skip</code> / <code>-</code> to keep current, or <code>/cancel</code>:"
    )


async def _commit_wizard(data: dict) -> str:
    target_id = int(data["target_id"])
    vals = data["values"]
    if data["wizard_game"] == "word":
        mode_updates = {
            4: (int(vals["p4"]), int(vals["w4"]), None),
            5: (int(vals["p5"]), int(vals["w5"]), None),
            6: (int(vals["p6"]), int(vals["w6"]), None),
        }
        await set_wordyan_mode_full_stats(
            target_id,
            mode_updates,
            first_name=data.get("target_name"),
            username=data.get("target_user"),
        )
        wordyan_engine.invalidate_cached_stats(target_id)
        invalidate_all_stats_caches(target_id)
        return "✅ <b>Wordyan stats updated via wizard!</b>"

    await set_abacus_full_stats(
        target_id,
        int(vals["axp"]),
        int(vals["asolves"]),
        int(vals["aplayed"]),
        int(vals["awins"]),
    )
    invalidate_all_stats_caches(target_id)
    return "✅ <b>Abacus stats updated via wizard!</b>"


@admin_router.message(Command("setstats"), F.chat.type == ChatType.PRIVATE)
async def cmd_setstats(message: Message, state: FSMContext) -> None:
    if not await _require_admin(message):
        return

    await state.clear()
    args = _get_args(message)
    target_id, target_user, target_name = await _resolve_target(message, args[0] if args else None)
    if not target_id:
        await message.answer(
            "Usage: <code>/setstats &lt;user_id_or_@username&gt;</code> (or reply to a user's message)",
            parse_mode="HTML",
        )
        return

    snap = await _load_player_stat_snapshot(target_id, fallback_name=target_name, fallback_username=target_user)
    await message.answer(
        _build_setstats_card_text(snap),
        reply_markup=get_setstats_main_kb(target_id),
        parse_mode="HTML",
    )


@admin_router.callback_query(F.data.startswith("astat_"), F.chat.type == ChatType.PRIVATE)
async def on_admin_setstats_callback(callback: CallbackQuery, state: FSMContext) -> None:
    asyncio.create_task(safe_callback_answer(callback))
    if not callback.from_user or not await is_admin_or_owner(callback.from_user.id):
        return

    data_str = callback.data or ""
    if data_str == "astat_cancel":
        await state.clear()
        if callback.message:
            try:
                await callback.message.delete()
            except Exception:
                await safe_edit_text(callback.message, "❌ Stat editor closed.", reply_markup=None, parse_mode="HTML")
        return

    parts = data_str.split("_")
    action = parts[1]

    if action == "home":
        target_id = int(parts[2])
        await state.clear()
        snap = await _load_player_stat_snapshot(target_id)
        await safe_edit_text(
            callback.message,
            _build_setstats_card_text(snap),
            reply_markup=get_setstats_main_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "single":
        target_id = int(parts[2])
        await safe_edit_text(
            callback.message,
            f"✏️ <b>EDIT SINGLE STAT</b>\n━━━━━━━━━━━━━━━━━━━━\nSelect a stat to update for <code>{target_id}</code>:",
            reply_markup=get_setstats_single_grid_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "ed":
        target_id = int(parts[2])
        stat_key = parts[3]
        stat_label = _SINGLE_STAT_LABELS.get(stat_key)
        if not stat_label:
            return

        snap = await _load_player_stat_snapshot(target_id)
        current_val = int(snap.get(stat_key, 0))
        await state.set_state(AdminSetStatStates.waiting_single_value)
        await state.update_data(
            target_id=target_id,
            stat_key=stat_key,
            stat_label=stat_label,
            target_name=snap["first_name"],
            target_user=snap["username"],
            panel_chat_id=callback.message.chat.id if callback.message else None,
            panel_message_id=callback.message.message_id if callback.message else None,
        )
        await safe_edit_text(
            callback.message,
            f"✏️ <b>Edit {stat_label}</b>\n"
            f"Current Value: <code>{current_val:,}</code>\n\n"
            f"Send the new integer value for <b>{stat_label}</b> (or <code>/cancel</code>):",
            reply_markup=get_setstats_prompt_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "resetask":
        target_id = int(parts[2])
        await safe_edit_text(
            callback.message,
            f"⚠️ <b>CONFIRM RESET ALL STATS</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Are you sure you want to reset <b>ALL Wordyan &amp; Abacus stats</b> to <code>0</code> for <code>{target_id}</code>?",
            reply_markup=get_setstats_reset_confirm_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "resetdo":
        target_id = int(parts[2])
        await state.clear()
        await asyncio.gather(
            reset_wordyan_stats(target_id),
            reset_abacus_stats(target_id),
        )
        wordyan_engine.invalidate_cached_stats(target_id)
        invalidate_all_stats_caches(target_id)
        _dispatch_admin_audit(
            callback.bot,
            callback.from_user,
            "/setstats",
            target=f"<code>{target_id}</code>",
            details="Reset all Wordyan & Abacus stats to 0",
            chat=callback.message.chat if callback.message else None,
        )
        snap = await _load_player_stat_snapshot(target_id)
        await safe_edit_text(
            callback.message,
            _build_setstats_card_text(snap, banner="✅ <b>All Wordyan &amp; Abacus stats reset to 0.</b>"),
            reply_markup=get_setstats_main_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "wizmenu":
        target_id = int(parts[2])
        await safe_edit_text(
            callback.message,
            f"📝 <b>SET ALL STATS (WIZARD)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Choose which game's stats to configure for <code>{target_id}</code>:",
            reply_markup=get_setstats_wizard_menu_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "wiz":
        target_id = int(parts[2])
        game = parts[3]
        snap = await _load_player_stat_snapshot(target_id)
        if game == "word":
            steps = [
                ("p4", "4L Points", snap["p4"]),
                ("w4", "4L Wins", snap["w4"]),
                ("p5", "5L Points", snap["p5"]),
                ("w5", "5L Wins", snap["w5"]),
                ("p6", "6L Points", snap["p6"]),
                ("w6", "6L Wins", snap["w6"]),
            ]
        elif game == "abacus":
            steps = [
                ("axp", "Abacus XP", snap["axp"]),
                ("asolves", "Abacus Solves", snap["asolves"]),
                ("aplayed", "Abacus Played", snap["aplayed"]),
                ("awins", "Abacus BR Wins", snap["awins"]),
            ]
        else:
            return

        wiz_data = {
            "target_id": target_id,
            "target_name": snap["first_name"],
            "target_user": snap["username"],
            "wizard_game": game,
            "steps": steps,
            "step_idx": 0,
            "values": {},
            "panel_chat_id": callback.message.chat.id if callback.message else None,
            "panel_message_id": callback.message.message_id if callback.message else None,
        }
        await state.set_state(AdminSetStatStates.wizard_step)
        await state.set_data(wiz_data)
        await safe_edit_text(
            callback.message,
            _format_wizard_step_text(wiz_data),
            reply_markup=get_setstats_wizard_step_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "wizskip":
        target_id = int(parts[2])
        cur_state = await state.get_state()
        if cur_state != AdminSetStatStates.wizard_step.state:
            return

        wiz_data = await state.get_data()
        if int(wiz_data.get("target_id", 0)) != target_id:
            return

        steps = wiz_data["steps"]
        idx = wiz_data["step_idx"]
        key, _, current_val = steps[idx]
        wiz_data["values"][key] = int(current_val)
        wiz_data["step_idx"] = idx + 1

        if wiz_data["step_idx"] >= len(steps):
            banner = await _commit_wizard(wiz_data)
            await state.clear()
            _dispatch_admin_audit(
                callback.bot,
                callback.from_user,
                "/setstats",
                target=f"<code>{target_id}</code>",
                details=f"Completed {wiz_data['wizard_game'].title()} stats wizard",
                chat=callback.message.chat if callback.message else None,
            )
            snap = await _load_player_stat_snapshot(target_id)
            await safe_edit_text(
                callback.message,
                _build_setstats_card_text(snap, banner=banner),
                reply_markup=get_setstats_main_kb(target_id),
                parse_mode="HTML",
            )
            return

        await state.set_data(wiz_data)
        await safe_edit_text(
            callback.message,
            _format_wizard_step_text(wiz_data),
            reply_markup=get_setstats_wizard_step_kb(target_id),
            parse_mode="HTML",
        )
        return


@admin_router.message(StateFilter(AdminSetStatStates.waiting_single_value), F.text & ~F.text.startswith("/"), F.chat.type == ChatType.PRIVATE)
async def on_admin_single_stat_input(message: Message, state: FSMContext) -> None:
    if not await _require_admin(message):
        return

    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("❌ Please send a valid integer <code>&gt;= 0</code> (or <code>/cancel</code>).", parse_mode="HTML")
        return

    new_val = int(raw)
    data = await state.get_data()
    target_id = int(data["target_id"])
    stat_key = data["stat_key"]
    stat_label = data["stat_label"]

    if stat_key in ("p4", "w4", "p5", "w5", "p6", "w6", "wgames"):
        await update_wordyan_single_stat(
            target_id,
            stat_key,
            new_val,
            first_name=data.get("target_name"),
            username=data.get("target_user"),
        )
        wordyan_engine.invalidate_cached_stats(target_id)
    else:
        await update_abacus_single_stat(
            target_id,
            stat_key,
            new_val,
            username=data.get("target_user"),
        )
    invalidate_all_stats_caches(target_id)

    panel_chat_id = data.get("panel_chat_id")
    panel_msg_id = data.get("panel_message_id")
    if panel_chat_id and panel_msg_id:
        try:
            await message.bot.edit_message_reply_markup(
                chat_id=panel_chat_id,
                message_id=panel_msg_id,
                reply_markup=None,
            )
        except Exception:
            pass

    await state.clear()
    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/setstats",
        target=f"<code>{target_id}</code>",
        details=f"Updated {html.escape(stat_label)} to <code>{new_val:,}</code>",
        chat=message.chat,
    )
    snap = await _load_player_stat_snapshot(target_id)
    await message.answer(
        _build_setstats_card_text(
            snap,
            banner=f"✅ Updated <b>{stat_label}</b> to <code>{new_val:,}</code>.",
        ),
        reply_markup=get_setstats_main_kb(target_id),
        parse_mode="HTML",
    )


@admin_router.message(StateFilter(AdminSetStatStates.wizard_step), F.text & ~F.text.startswith("/"), F.chat.type == ChatType.PRIVATE)
async def on_admin_wizard_step_input(message: Message, state: FSMContext) -> None:
    if not await _require_admin(message):
        return

    raw = (message.text or "").strip()
    wiz_data = await state.get_data()
    steps = wiz_data["steps"]
    idx = wiz_data["step_idx"]
    target_id = int(wiz_data["target_id"])
    key, _, current_val = steps[idx]

    if raw.lower() in ("skip", "-"):
        chosen_val = int(current_val)
    elif raw.isdigit():
        chosen_val = int(raw)
    else:
        await message.answer(
            "❌ Send an integer <code>&gt;= 0</code>, send <code>skip</code> / <code>-</code> to keep current, or <code>/cancel</code>.",
            parse_mode="HTML",
        )
        return

    wiz_data["values"][key] = chosen_val
    wiz_data["step_idx"] = idx + 1

    panel_chat_id = wiz_data.get("panel_chat_id")
    panel_msg_id = wiz_data.get("panel_message_id")
    if panel_chat_id and panel_msg_id:
        try:
            await message.bot.edit_message_reply_markup(
                chat_id=panel_chat_id,
                message_id=panel_msg_id,
                reply_markup=None,
            )
        except Exception:
            pass

    if wiz_data["step_idx"] >= len(steps):
        banner = await _commit_wizard(wiz_data)
        await state.clear()
        _dispatch_admin_audit(
            message.bot,
            message.from_user,
            "/setstats",
            target=f"<code>{target_id}</code>",
            details=f"Completed {wiz_data['wizard_game'].title()} stats wizard",
            chat=message.chat,
        )
        snap = await _load_player_stat_snapshot(target_id)
        await message.answer(
            _build_setstats_card_text(snap, banner=banner),
            reply_markup=get_setstats_main_kb(target_id),
            parse_mode="HTML",
        )
        return

    sent = await message.answer(
        _format_wizard_step_text(wiz_data),
        reply_markup=get_setstats_wizard_step_kb(target_id),
        parse_mode="HTML",
    )
    wiz_data["panel_chat_id"] = sent.chat.id
    wiz_data["panel_message_id"] = sent.message_id
    await state.set_data(wiz_data)


# ==============================================================================
# WORDYAN DICTIONARY MANAGEMENT (/addword, /delword + aliases)
# ==============================================================================

@admin_router.message(Command("addword", "wordadd"), F.chat.type == ChatType.PRIVATE)
async def cmd_addword(message: Message) -> None:
    if not await _require_admin(message):
        return

    args = _get_args(message)
    if not args:
        await message.answer("Usage: <code>/addword &lt;word&gt;</code>", parse_mode="HTML")
        return

    word = args[0].strip().lower()
    if not word.isalpha() or len(word) not in WORDYAN_VALID_LENGTHS:
        await message.answer("❌ Word length must be 4, 5, or 6 letters.")
        return

    if await check_word_exists(word):
        await message.answer(f"⚠️ Word <code>{word.upper()}</code> already exists in the database.", parse_mode="HTML")
        return

    await add_word(word, len(word), True, True, message.from_user.id)
    wordyan_engine.add_word_memory(word, len(word), True, True)
    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/addword",
        target=f"<code>{word.upper()}</code>",
        details=f"Added {len(word)}-letter word to Wordyan dictionary",
        chat=message.chat,
    )
    await message.answer(f"✅ Word <code>{word.upper()}</code> added successfully!", parse_mode="HTML")


@admin_router.message(Command("delword", "worddel", "wordremove"), F.chat.type == ChatType.PRIVATE)
async def cmd_delword(message: Message) -> None:
    if not await _require_admin(message):
        return

    args = _get_args(message)
    if not args:
        await message.answer("Usage: <code>/delword &lt;word&gt;</code>", parse_mode="HTML")
        return

    word = args[0].strip().lower()
    if not await check_word_exists(word):
        await message.answer(f"⚠️ Word <code>{word.upper()}</code> does not exist in the database.", parse_mode="HTML")
        return

    await remove_word(word)
    wordyan_engine.remove_word_memory(word)
    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/delword",
        target=f"<code>{word.upper()}</code>",
        details="Removed word from Wordyan dictionary",
        chat=message.chat,
    )
    await message.answer(f"🗑️ Word <code>{word.upper()}</code> deleted successfully.", parse_mode="HTML")


# ==============================================================================
# CHAINWORD DICTIONARY MANAGEMENT (/addchainword, /delchainword)
# ==============================================================================

@admin_router.message(Command("addchainword"), F.chat.type == ChatType.PRIVATE)
async def cmd_addchainword(message: Message) -> None:
    if not await _require_admin(message):
        return

    args = _get_args(message)
    if not args:
        await message.answer("Usage: <code>/addchainword &lt;word&gt;</code>", parse_mode="HTML")
        return

    ok, reply_msg = add_chain_word(args[0])
    if ok:
        _dispatch_admin_audit(
            message.bot,
            message.from_user,
            "/addchainword",
            target=f"<code>{html.escape(args[0].strip().upper())}</code>",
            details="Added word to ChainWord dictionary",
            chat=message.chat,
        )
    await message.answer(reply_msg, parse_mode="HTML")


@admin_router.message(Command("delchainword"), F.chat.type == ChatType.PRIVATE)
async def cmd_delchainword(message: Message) -> None:
    if not await _require_admin(message):
        return

    args = _get_args(message)
    if not args:
        await message.answer("Usage: <code>/delchainword &lt;word&gt;</code>", parse_mode="HTML")
        return

    ok, reply_msg = remove_chain_word(args[0])
    if ok:
        _dispatch_admin_audit(
            message.bot,
            message.from_user,
            "/delchainword",
            target=f"<code>{html.escape(args[0].strip().upper())}</code>",
            details="Removed word from ChainWord dictionary",
            chat=message.chat,
        )
    await message.answer(reply_msg, parse_mode="HTML")



# ==============================================================================
# INTERACTIVE CHAINWORD STATS EDITOR (/setchainstats)
# ==============================================================================

_CHAIN_STAT_FIELDS: List[Tuple[str, str, bool]] = [
    ("classic_played", "Classic Played", False),
    ("classic_wins", "Classic Wins", False),
    ("elim_played", "Elimination Played", False),
    ("elim_wins", "Elimination Wins", False),
    ("banned_played", "Banned Letter Played", False),
    ("banned_wins", "Banned Letter Wins", False),
    ("required_played", "Required Letter Played", False),
    ("required_wins", "Required Letter Wins", False),
    ("chaos_played", "Chaos Mode Played", False),
    ("chaos_wins", "Chaos Mode Wins", False),
    ("words_played", "Valid Words Played", False),
    ("longest_word", "Longest Word", True),
]

_CHAIN_STAT_LABEL_MAP: Dict[str, Tuple[str, bool]] = {
    key: (label, is_text) for key, label, is_text in _CHAIN_STAT_FIELDS
}


async def _load_chain_stat_snapshot(
    target_id: int,
    fallback_name: Optional[str] = None,
    fallback_username: Optional[str] = None,
) -> dict:
    found, c_prof = await asyncio.gather(
        find_user_by_target(str(target_id)),
        get_chainword_stats(target_id),
    )

    username = (
        (c_prof.get("username") if c_prof else None)
        or (found.get("username") if found else None)
        or fallback_username
    )
    first_name = (
        (c_prof.get("first_name") if c_prof else None)
        or (found.get("first_name") if found else None)
        or fallback_name
    )
    if first_name and username:
        display_name = f"{first_name} (@{username})"
    elif first_name:
        display_name = first_name
    elif username:
        display_name = f"@{username}"
    else:
        display_name = f"User_{target_id}"

    c = c_prof or {}
    return {
        "user_id": target_id,
        "display_name": display_name,
        "first_name": first_name,
        "username": username,
        "classic_played": int(c.get("classic_played", 0) or 0),
        "classic_wins": int(c.get("classic_wins", 0) or 0),
        "elim_played": int(c.get("elim_played", 0) or 0),
        "elim_wins": int(c.get("elim_wins", 0) or 0),
        "banned_played": int(c.get("banned_played", 0) or 0),
        "banned_wins": int(c.get("banned_wins", 0) or 0),
        "required_played": int(c.get("required_played", 0) or 0),
        "required_wins": int(c.get("required_wins", 0) or 0),
        "chaos_played": int(c.get("chaos_played", 0) or 0),
        "chaos_wins": int(c.get("chaos_wins", 0) or 0),
        "words_played": int(c.get("words_played", 0) or 0),
        "longest_word": str(c.get("longest_word", "") or "").strip().upper(),
    }


def _build_setchainstats_card_text(snap: dict, banner: Optional[str] = None) -> str:
    safe_name = html.escape(snap["display_name"])
    header = f"{banner}\n\n" if banner else ""
    total_played = (
        snap["classic_played"]
        + snap["elim_played"]
        + snap["banned_played"]
        + snap["required_played"]
        + snap["chaos_played"]
    )
    total_wins = (
        snap["classic_wins"]
        + snap["elim_wins"]
        + snap["banned_wins"]
        + snap["required_wins"]
        + snap["chaos_wins"]
    )
    longest = html.escape(snap["longest_word"]) if snap["longest_word"] else "—"
    return (
        f"{header}"
        f"🔗 <b>CHAINWORD STATS EDITOR</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Player:</b> {safe_name} (<code>{snap['user_id']}</code>)\n\n"
        f"🎮 <b>Total Matches / Wins:</b> <code>{total_played:,}</code> / <code>{total_wins:,}</code>\n"
        f"🔤 <b>Valid Words Played:</b> <code>{snap['words_played']:,}</code>\n"
        f"📏 <b>Longest Word:</b> <code>{longest}</code>\n\n"
        f"📊 <b>Mode Breakdown (Played | Wins):</b>\n"
        f"• 🔥 <b>Classic:</b> <code>{snap['classic_played']:,} | {snap['classic_wins']:,}</code>\n"
        f"• 📏 <b>Elimination:</b> <code>{snap['elim_played']:,} | {snap['elim_wins']:,}</code>\n"
        f"• 🚫 <b>Banned Letter:</b> <code>{snap['banned_played']:,} | {snap['banned_wins']:,}</code>\n"
        f"• 🎯 <b>Required Letter:</b> <code>{snap['required_played']:,} | {snap['required_wins']:,}</code>\n"
        f"• ⚡ <b>Chaos Mode:</b> <code>{snap['chaos_played']:,} | {snap['chaos_wins']:,}</code>"
    )


def _format_chain_wizard_step_text(data: dict) -> str:
    steps = data["steps"]
    idx = data["step_idx"]
    _, label, is_text, current_val = steps[idx]
    if is_text:
        cur_disp = html.escape(current_val) if current_val else "—"
        prompt_hint = "Send an A-Z word (or <code>clear</code> to erase), send <code>skip</code> / <code>-</code> to keep current, or <code>/cancel</code>:"
    else:
        cur_disp = f"{int(current_val):,}"
        prompt_hint = "Send a new integer <code>&gt;= 0</code>, send <code>skip</code> / <code>-</code> to keep current, or <code>/cancel</code>:"
    return (
        f"📝 <b>CHAINWORD WIZARD — Step {idx + 1}/{len(steps)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Stat: <b>{label}</b>\n"
        f"Current Value: <code>{cur_disp}</code>\n\n"
        f"{prompt_hint}"
    )


@admin_router.message(Command("setchainstats"), F.chat.type == ChatType.PRIVATE)
async def cmd_setchainstats(message: Message, state: FSMContext) -> None:
    if not await _require_admin(message):
        return

    await state.clear()
    args = _get_args(message)
    target_id, target_user, target_name = await _resolve_target(message, args[0] if args else None)
    if not target_id:
        await message.answer(
            "Usage: <code>/setchainstats &lt;user_id_or_@username&gt;</code> (or reply to a user's message)",
            parse_mode="HTML",
        )
        return

    snap = await _load_chain_stat_snapshot(target_id, fallback_name=target_name, fallback_username=target_user)
    await message.answer(
        _build_setchainstats_card_text(snap),
        reply_markup=get_setchainstats_main_kb(target_id),
        parse_mode="HTML",
    )


@admin_router.callback_query(F.data.startswith("acstat_"), F.chat.type == ChatType.PRIVATE)
async def on_admin_setchainstats_callback(callback: CallbackQuery, state: FSMContext) -> None:
    asyncio.create_task(safe_callback_answer(callback))
    if not callback.from_user or not await is_admin_or_owner(callback.from_user.id):
        return

    data_str = callback.data or ""
    if data_str == "acstat_cancel":
        await state.clear()
        if callback.message:
            try:
                await callback.message.delete()
            except Exception:
                await safe_edit_text(callback.message, "❌ ChainWord stat editor closed.", reply_markup=None, parse_mode="HTML")
        return

    parts = data_str.split("_", 3)
    action = parts[1]

    if action == "home":
        target_id = int(parts[2])
        await state.clear()
        snap = await _load_chain_stat_snapshot(target_id)
        await safe_edit_text(
            callback.message,
            _build_setchainstats_card_text(snap),
            reply_markup=get_setchainstats_main_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "single":
        target_id = int(parts[2])
        await safe_edit_text(
            callback.message,
            f"✏️ <b>EDIT CHAINWORD STAT</b>\n━━━━━━━━━━━━━━━━━━━━\nSelect a stat to update for <code>{target_id}</code>:",
            reply_markup=get_setchainstats_single_grid_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "ed":
        target_id = int(parts[2])
        stat_key = parts[3]
        meta = _CHAIN_STAT_LABEL_MAP.get(stat_key)
        if not meta:
            return
        stat_label, is_text = meta

        snap = await _load_chain_stat_snapshot(target_id)
        current_val = snap.get(stat_key, "" if is_text else 0)
        cur_disp = html.escape(current_val or "—") if is_text else f"{int(current_val):,}"

        await state.set_state(AdminSetChainStatStates.waiting_single_value)
        await state.update_data(
            target_id=target_id,
            stat_key=stat_key,
            stat_label=stat_label,
            is_text=is_text,
            target_name=snap["first_name"],
            target_user=snap["username"],
            panel_chat_id=callback.message.chat.id if callback.message else None,
            panel_message_id=callback.message.message_id if callback.message else None,
        )
        prompt_desc = (
            f"Send the new A-Z word for <b>{stat_label}</b> (or <code>clear</code> to erase, or <code>/cancel</code>):"
            if is_text
            else f"Send the new integer value for <b>{stat_label}</b> (or <code>/cancel</code>):"
        )
        await safe_edit_text(
            callback.message,
            f"✏️ <b>Edit {stat_label}</b>\n"
            f"Current Value: <code>{cur_disp}</code>\n\n"
            f"{prompt_desc}",
            reply_markup=get_setchainstats_prompt_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "resetask":
        target_id = int(parts[2])
        await safe_edit_text(
            callback.message,
            f"⚠️ <b>CONFIRM RESET CHAINWORD STATS</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Are you sure you want to reset <b>ALL ChainWord stats</b> to <code>0</code> for <code>{target_id}</code>?",
            reply_markup=get_setchainstats_reset_confirm_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "resetdo":
        target_id = int(parts[2])
        await state.clear()
        await reset_chainword_stats(target_id)
        _dispatch_admin_audit(
            callback.bot,
            callback.from_user,
            "/setchainstats",
            target=f"<code>{target_id}</code>",
            details="Reset all ChainWord stats to 0",
            chat=callback.message.chat if callback.message else None,
        )
        snap = await _load_chain_stat_snapshot(target_id)
        await safe_edit_text(
            callback.message,
            _build_setchainstats_card_text(snap, banner="✅ <b>All ChainWord stats reset to 0.</b>"),
            reply_markup=get_setchainstats_main_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "wiz":
        target_id = int(parts[2])
        snap = await _load_chain_stat_snapshot(target_id)
        steps = [
            (key, label, is_text, snap[key])
            for key, label, is_text in _CHAIN_STAT_FIELDS
        ]
        wiz_data = {
            "target_id": target_id,
            "target_name": snap["first_name"],
            "target_user": snap["username"],
            "steps": steps,
            "step_idx": 0,
            "values": {},
            "panel_chat_id": callback.message.chat.id if callback.message else None,
            "panel_message_id": callback.message.message_id if callback.message else None,
        }
        await state.set_state(AdminSetChainStatStates.wizard_step)
        await state.set_data(wiz_data)
        await safe_edit_text(
            callback.message,
            _format_chain_wizard_step_text(wiz_data),
            reply_markup=get_setchainstats_wizard_step_kb(target_id),
            parse_mode="HTML",
        )
        return

    if action == "wizskip":
        target_id = int(parts[2])
        cur_state = await state.get_state()
        if cur_state != AdminSetChainStatStates.wizard_step.state:
            return

        wiz_data = await state.get_data()
        if int(wiz_data.get("target_id", 0)) != target_id:
            return

        steps = wiz_data["steps"]
        idx = wiz_data["step_idx"]
        key, _, is_text, current_val = steps[idx]
        wiz_data["values"][key] = current_val if is_text else int(current_val)
        wiz_data["step_idx"] = idx + 1

        if wiz_data["step_idx"] >= len(steps):
            await set_chainword_full_stats(
                target_id,
                wiz_data["values"],
                first_name=wiz_data.get("target_name"),
                username=wiz_data.get("target_user"),
            )
            await state.clear()
            _dispatch_admin_audit(
                callback.bot,
                callback.from_user,
                "/setchainstats",
                target=f"<code>{target_id}</code>",
                details="Completed ChainWord stats wizard",
                chat=callback.message.chat if callback.message else None,
            )
            snap = await _load_chain_stat_snapshot(target_id)
            await safe_edit_text(
                callback.message,
                _build_setchainstats_card_text(snap, banner="✅ <b>ChainWord stats updated via wizard!</b>"),
                reply_markup=get_setchainstats_main_kb(target_id),
                parse_mode="HTML",
            )
            return

        await state.set_data(wiz_data)
        await safe_edit_text(
            callback.message,
            _format_chain_wizard_step_text(wiz_data),
            reply_markup=get_setchainstats_wizard_step_kb(target_id),
            parse_mode="HTML",
        )
        return


@admin_router.message(StateFilter(AdminSetChainStatStates.waiting_single_value), F.text & ~F.text.startswith("/"), F.chat.type == ChatType.PRIVATE)
async def on_admin_chain_single_stat_input(message: Message, state: FSMContext) -> None:
    if not await _require_admin(message):
        return

    raw = (message.text or "").strip()
    data = await state.get_data()
    target_id = int(data["target_id"])
    stat_key = data["stat_key"]
    stat_label = data["stat_label"]
    is_text = bool(data.get("is_text", False))

    if is_text:
        if raw.lower() in ("clear", "none", "-"):
            new_val = ""
            disp_val = "—"
        elif raw.isascii() and raw.isalpha() and 1 <= len(raw) <= 22:
            new_val = raw.upper()
            disp_val = html.escape(new_val)
        else:
            await message.answer(
                "❌ Please send pure ASCII A-Z letters (1–22 chars), <code>clear</code> to erase, or <code>/cancel</code>.",
                parse_mode="HTML",
            )
            return
    else:
        if not raw.isdigit():
            await message.answer("❌ Please send a valid integer <code>&gt;= 0</code> (or <code>/cancel</code>).", parse_mode="HTML")
            return
        new_val = int(raw)
        disp_val = f"{new_val:,}"

    await update_chainword_single_stat(
        target_id,
        stat_key,
        new_val,
        first_name=data.get("target_name"),
        username=data.get("target_user"),
    )

    panel_chat_id = data.get("panel_chat_id")
    panel_msg_id = data.get("panel_message_id")
    if panel_chat_id and panel_msg_id:
        try:
            await message.bot.edit_message_reply_markup(
                chat_id=panel_chat_id,
                message_id=panel_msg_id,
                reply_markup=None,
            )
        except Exception:
            pass

    await state.clear()
    _dispatch_admin_audit(
        message.bot,
        message.from_user,
        "/setchainstats",
        target=f"<code>{target_id}</code>",
        details=f"Updated {html.escape(stat_label)} to <code>{disp_val}</code>",
        chat=message.chat,
    )
    snap = await _load_chain_stat_snapshot(target_id)
    await message.answer(
        _build_setchainstats_card_text(
            snap,
            banner=f"✅ Updated <b>{stat_label}</b> to <code>{disp_val}</code>.",
        ),
        reply_markup=get_setchainstats_main_kb(target_id),
        parse_mode="HTML",
    )


@admin_router.message(StateFilter(AdminSetChainStatStates.wizard_step), F.text & ~F.text.startswith("/"), F.chat.type == ChatType.PRIVATE)
async def on_admin_chain_wizard_step_input(message: Message, state: FSMContext) -> None:
    if not await _require_admin(message):
        return

    raw = (message.text or "").strip()
    wiz_data = await state.get_data()
    steps = wiz_data["steps"]
    idx = wiz_data["step_idx"]
    target_id = int(wiz_data["target_id"])
    key, _, is_text, current_val = steps[idx]

    if raw.lower() in ("skip", "-"):
        chosen_val = current_val if is_text else int(current_val)
    elif is_text:
        if raw.lower() in ("clear", "none"):
            chosen_val = ""
        elif raw.isascii() and raw.isalpha() and 1 <= len(raw) <= 22:
            chosen_val = raw.upper()
        else:
            await message.answer(
                "❌ Send A-Z letters (1–22 chars), <code>clear</code>, <code>skip</code> / <code>-</code>, or <code>/cancel</code>.",
                parse_mode="HTML",
            )
            return
    elif raw.isdigit():
        chosen_val = int(raw)
    else:
        await message.answer(
            "❌ Send an integer <code>&gt;= 0</code>, send <code>skip</code> / <code>-</code> to keep current, or <code>/cancel</code>.",
            parse_mode="HTML",
        )
        return

    wiz_data["values"][key] = chosen_val
    wiz_data["step_idx"] = idx + 1

    panel_chat_id = wiz_data.get("panel_chat_id")
    panel_msg_id = wiz_data.get("panel_message_id")
    if panel_chat_id and panel_msg_id:
        try:
            await message.bot.edit_message_reply_markup(
                chat_id=panel_chat_id,
                message_id=panel_msg_id,
                reply_markup=None,
            )
        except Exception:
            pass

    if wiz_data["step_idx"] >= len(steps):
        await set_chainword_full_stats(
            target_id,
            wiz_data["values"],
            first_name=wiz_data.get("target_name"),
            username=wiz_data.get("target_user"),
        )
        await state.clear()
        _dispatch_admin_audit(
            message.bot,
            message.from_user,
            "/setchainstats",
            target=f"<code>{target_id}</code>",
            details="Completed ChainWord stats wizard",
            chat=message.chat,
        )
        snap = await _load_chain_stat_snapshot(target_id)
        await message.answer(
            _build_setchainstats_card_text(snap, banner="✅ <b>ChainWord stats updated via wizard!</b>"),
            reply_markup=get_setchainstats_main_kb(target_id),
            parse_mode="HTML",
        )
        return

    sent = await message.answer(
        _format_chain_wizard_step_text(wiz_data),
        reply_markup=get_setchainstats_wizard_step_kb(target_id),
        parse_mode="HTML",
    )
    wiz_data["panel_chat_id"] = sent.chat.id
    wiz_data["panel_message_id"] = sent.message_id
    await state.set_data(wiz_data)


# ==============================================================================
# /banlist COMMAND & INTERACTIVE PAGINATION / QUICK-UNBAN (DM-ONLY, ADMIN_IDS)
# ==============================================================================

_BANLIST_PAGE_SIZE: int = 8


async def _render_banlist_page(page: int) -> Tuple[str, object]:
    page = max(1, page)
    offset = (page - 1) * _BANLIST_PAGE_SIZE
    rows, total = await get_banned_users(limit=_BANLIST_PAGE_SIZE, offset=offset)
    total_pages = max(1, (total + _BANLIST_PAGE_SIZE - 1) // _BANLIST_PAGE_SIZE)
    if page > total_pages:
        page = total_pages
        offset = (page - 1) * _BANLIST_PAGE_SIZE
        rows, total = await get_banned_users(limit=_BANLIST_PAGE_SIZE, offset=offset)
    text = format_banlist_card(rows, total_banned=total, page=page, total_pages=total_pages)
    kb = get_banlist_kb(rows, page=page, total_pages=total_pages)
    return text, kb


@admin_router.message(Command("banlist"), F.chat.type == ChatType.PRIVATE)
async def cmd_banlist(message: Message) -> None:
    if not await _require_owner_dm(message):
        return
    text, kb = await _render_banlist_page(1)
    await safe_answer(message, text, reply_markup=kb)


@admin_router.callback_query(F.data.startswith("banlist_"), F.chat.type == ChatType.PRIVATE)
async def on_banlist_callback(callback: CallbackQuery) -> None:
    user = callback.from_user
    if not user or not is_owner(user.id):
        await safe_callback_answer(callback, "🚫 Owner permission required.", show_alert=True)
        return

    data = callback.data or ""
    if data == "banlist_page_noop":
        await safe_callback_answer(callback)
        return

    if data == "banlist_close":
        await safe_callback_answer(callback)
        await safe_edit_text(
            callback.message,
            format_game_feedback("🛑", "CLOSED", "Banlist closed."),
            reply_markup=None,
        )
        return

    if data == "banlist_open":
        await safe_callback_answer(callback)
        text, kb = await _render_banlist_page(1)
        await safe_edit_text(callback.message, text, reply_markup=kb)
        return

    if data.startswith("banlist_page_"):
        raw_page = data.removeprefix("banlist_page_")
        page = int(raw_page) if raw_page.isdigit() else 1
        await safe_callback_answer(callback)
        text, kb = await _render_banlist_page(page)
        await safe_edit_text(callback.message, text, reply_markup=kb)
        return

    if data.startswith("banlist_unban_"):
        parts = data.split("_")
        # banlist_unban_<uid>_<page>
        if len(parts) < 4 or not parts[2].isdigit():
            await safe_callback_answer(callback, "Invalid unban target.", show_alert=True)
            return
        target_id = int(parts[2])
        page = int(parts[3]) if parts[3].isdigit() else 1
        await set_user_ban(target_id, False)
        _dispatch_admin_audit(
            callback.bot,
            user,
            "/unban",
            target=f"<code>{target_id}</code>",
            details="Quick-unban from /banlist",
            chat=callback.message.chat if callback.message else None,
        )
        await safe_callback_answer(callback, f"✅ Unbanned {target_id}")
        text, kb = await _render_banlist_page(page)
        await safe_edit_text(callback.message, text, reply_markup=kb)
        return

    await safe_callback_answer(callback)


# ==============================================================================
# OWNER DM-ONLY STAT TRANSFER (/transferstats <old_uid> <new_uid>)
# ==============================================================================

def _format_transfer_snap_line(snap: dict) -> str:
    w = snap["wordyan"]
    a = snap["abacus"]
    c = snap["chainword"]
    ab_lvl, ab_badge, _, _ = get_abacus_level_progress(a["total_xp"])
    cw_matches = (
        c["classic_played"] + c["elim_played"] + c["banned_played"]
        + c["required_played"] + c["chaos_played"]
    )
    cw_wins = (
        c["classic_wins"] + c["elim_wins"] + c["banned_wins"]
        + c["required_wins"] + c["chaos_wins"]
    )
    raw_lw = (c.get("longest_word") or "").strip()
    lw = trunc(raw_lw, 18) if raw_lw else "—"
    raw_uname = (snap.get("username") or "").strip().lstrip("@")
    if raw_uname.startswith("User_") and raw_uname[5:].isdigit():
        raw_uname = ""
    uname_txt = f"<code>{trunc(f'@{raw_uname}', 18)}</code>" if raw_uname else "<i>No username</i>"
    return (
        f"  • 👤 <b>Username:</b> {uname_txt}\n"
        f"  • 🔤 <b>Wordyan:</b> <code>{w['total_score']}</code> pts · "
        f"<code>{w['games_won']}/{w['total_games']}</code> wins\n"
        f"  • 🧮 <b>Abacus:</b> <code>{a['total_xp']}</code> XP "
        f"(Lv {ab_lvl} {html.escape(ab_badge)}) · <code>{a['correct_answers']}</code> solves · "
        f"<code>{a['mp_wins']}/{a['mp_played']}</code> BR\n"
        f"  • ⚡ <b>ChainWord:</b> <code>{cw_wins}/{cw_matches}</code> wins · "
        f"<code>{c['words_played']}</code> words · Best: <code>{lw}</code>"
    )


@admin_router.message(Command("transferstats"), F.chat.type == ChatType.PRIVATE)
async def cmd_transferstats(message: Message) -> None:
    if not await _require_owner_dm(message):
        return

    args = _get_args(message)
    if len(args) != 2 or not args[0].lstrip("-").isdigit() or not args[1].lstrip("-").isdigit():
        await safe_answer(
            message,
            format_error(
                "INVALID USAGE",
                "Usage: <code>/transferstats &lt;old_uid&gt; &lt;new_uid&gt;</code>",
            ),
        )
        return

    old_uid = int(args[0])
    new_uid = int(args[1])
    if old_uid <= 0 or new_uid <= 0:
        await safe_answer(
            message,
            format_error("INVALID UID", "Both user IDs must be positive integers."),
        )
        return
    if old_uid == new_uid:
        await safe_answer(
            message,
            format_error("INVALID TRANSFER", "Old UID and New UID cannot be the same."),
        )
        return

    preview = await get_transfer_preview(old_uid, new_uid)
    old_snap = preview["old"]
    new_snap = preview["new"]
    if not old_snap["exists"]:
        await safe_answer(
            message,
            format_error("USER NOT FOUND", f"Source user <code>{old_uid}</code> does not exist in the database."),
        )
        return

    mode_label = "Merge into existing stats" if new_snap["exists"] else "Direct move (auto-create New UID)"
    text = (
        f"🔁 <b>CONFIRM STAT TRANSFER</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"<blockquote>"
        f"• <b>Route:</b> <code>{old_uid}</code> → <code>{new_uid}</code>\n"
        f"• <b>Mode:</b> {mode_label}\n"
        f"• <b>Warning:</b> Source stats for <code>{old_uid}</code> will be wiped after transfer.\n\n"
        f"📤 <b>Source (<code>{old_uid}</code>):</b>\n"
        f"{_format_transfer_snap_line(old_snap)}\n\n"
        f"📥 <b>Destination (<code>{new_uid}</code>):</b>\n"
        f"{_format_transfer_snap_line(new_snap)}"
        f"</blockquote>"
    )
    await safe_answer(message, text, reply_markup=get_transfer_confirm_kb(old_uid, new_uid))


@admin_router.callback_query(F.data.startswith("xfer_"), F.chat.type == ChatType.PRIVATE)
async def on_transferstats_callback(callback: CallbackQuery) -> None:
    user = callback.from_user
    if not user or not is_owner(user.id):
        await safe_callback_answer(callback, "🚫 Owner only.", show_alert=True)
        return
    if not callback.message:
        await safe_callback_answer(callback)
        return

    parts = (callback.data or "").split("_")
    if len(parts) != 4:
        await safe_callback_answer(callback, "Invalid action.", show_alert=True)
        return

    action = parts[1]
    try:
        old_uid = int(parts[2])
        new_uid = int(parts[3])
    except ValueError:
        await safe_callback_answer(callback, "Invalid user ID in callback.", show_alert=True)
        return

    if action == "cancel":
        await safe_callback_answer(callback, "Transfer cancelled.")
        await safe_edit_text(
            callback.message,
            format_game_feedback(
                "❌",
                "TRANSFER CANCELLED",
                f"Cancelled stat transfer from <code>{old_uid}</code> → <code>{new_uid}</code>.",
            ),
            reply_markup=None,
        )
        return

    if action != "confirm":
        await safe_callback_answer(callback)
        return

    # Answer callback immediately so Telegram's button never hangs while DB runs
    await safe_callback_answer(callback, "⏳ Transferring stats...")

    try:
        res = await transfer_user_stats(old_uid, new_uid)
        invalidate_all_stats_caches()

        summary_text = (
            f"✅ <b>STAT TRANSFER COMPLETE</b>\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"<blockquote>"
            f"• <b>Transfer:</b> <code>{old_uid}</code> → <code>{new_uid}</code>\n\n"
            f"📤 <b>Before — Old UID (<code>{old_uid}</code>):</b>\n"
            f"{_format_transfer_snap_line(res['before_old'])}\n\n"
            f"📥 <b>Before — New UID (<code>{new_uid}</code>):</b>\n"
            f"{_format_transfer_snap_line(res['before_new'])}\n\n"
            f"🧹 <b>After — Old UID (<code>{old_uid}</code>):</b> <i>Wiped to 0</i>\n\n"
            f"🏆 <b>After — New UID (<code>{new_uid}</code>):</b>\n"
            f"{_format_transfer_snap_line(res['after_new'])}"
            f"</blockquote>"
        )
        await safe_edit_text(callback.message, summary_text, reply_markup=None)
    except ValueError as exc:
        await safe_edit_text(
            callback.message,
            format_error("TRANSFER FAILED", html.escape(str(exc))),
            reply_markup=None,
        )
        return
    except Exception as exc:
        logger.exception("Stat transfer failed (%s -> %s)", old_uid, new_uid)
        await safe_edit_text(
            callback.message,
            format_error("TRANSFER FAILED", f"SQL/Runtime error: <code>{html.escape(str(exc))}</code>"),
            reply_markup=None,
        )
        return

    asyncio.create_task(
        _bg_send_admin_audit_report(
            callback.bot,
            actor_id=user.id,
            actor_name=user.first_name or "Owner",
            actor_username=user.username,
            action="TRANSFER STATS",
            target=f"<code>{old_uid}</code> → <code>{new_uid}</code>",
            details="Transferred Wordyan, Abacus & ChainWord stats and wiped source UID.",
            chat=callback.message.chat,
        )
    )


# ==============================================================================
# GROUP FALLBACK FOR ADMIN COMMANDS & CALLBACKS (DM-ONLY ENFORCEMENT)
# ==============================================================================

_ADMIN_COMMANDS = (
    "owner", "addadmin", "removeadmin", "admins", "groups", "botstats",
    "maintenance", "broadcast", "ban", "unban", "banlist", "playerinfo",
    "activematches", "stopmatch", "setxp", "setwordxp", "setabacusxp",
    "addxp", "addwordxp", "addabacusxp", "resetstats", "setstats",
    "setchainstats", "transferstats", "addword", "wordadd", "delword", "worddel",
    "wordremove", "addchainword", "delchainword",
)


@admin_router.message(Command(*_ADMIN_COMMANDS), F.chat.type != ChatType.PRIVATE)
async def on_admin_cmd_in_group(message: Message) -> None:
    await safe_answer(
        message,
        format_error("ACCESS DENIED", "This command is restricted to bot DM only."),
    )


@admin_router.callback_query(
    F.data.startswith(("astat_", "acstat_", "banlist_", "xfer_")),
    F.chat.type != ChatType.PRIVATE,
)
async def on_admin_callback_in_group(callback: CallbackQuery) -> None:
    await safe_callback_answer(
        callback,
        "🚫 Admin controls are restricted to bot DM only.",
        show_alert=True,
    )
