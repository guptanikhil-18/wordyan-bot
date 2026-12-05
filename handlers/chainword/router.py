"""
handlers/chainword/router.py
----------------------------
Isolated aiogram Router for the ChainWord multiplayer group game (/chain)
and standalone /chainstats command.
"""

import asyncio
import html
import logging
from typing import Any, Dict, List, Optional, Set, Tuple

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import BaseFilter, ChatMemberUpdatedFilter, Command, IS_MEMBER, IS_NOT_MEMBER
from aiogram.types import CallbackQuery, ChatMemberUpdated, Message

from database.chainword_repo import (
    get_chainword_stats,
    record_chainword_match_results,
)
from database.common_repo import find_user_by_target, is_admin_or_owner
from handlers.chainword.dictionary import CHAIN_WORDS
from handlers.chainword.engine import (
    CHAIN_LOBBY_TIMEOUT,
    CHAIN_MIN_PLAYERS,
    CHAIN_MODES,
    ChainMatch,
    ChainPlayer,
    chain_engine,
)
from keyboards.chainword_kb import (
    get_chain_end_kb,
    get_chain_lobby_kb,
    get_chain_mode_kb,
)
from middlewares.access import guard_maintenance
from utils.chat_lock import (
    check_chat_game_available,
    format_chat_busy_message,
    get_chat_start_lock,
)
from utils.telegram_helpers import (
    safe_callback_answer,
    safe_edit_reply_markup,
    safe_edit_text,
)

logger = logging.getLogger(__name__)
chainword_router = Router(name="chainword")


# ==============================================================================
# HELPERS & STRICT MESSAGE FILTER
# ==============================================================================

class _ActiveChainTurnFilter(BaseFilter):
    """
    Matches ONLY when a single pure ASCII A-Z word is sent by the active turn
    player of a running ChainWord match in this chat.
    All messages from non-active players and casual multi-word chat are ignored.
    """

    async def __call__(self, message: Message) -> bool:
        if not message.from_user or not message.text:
            return False
        text = message.text.strip()
        if not text or any(ch.isspace() for ch in text) or not text.isascii() or not text.isalpha():
            return False
        return chain_engine.is_active_turn_player(message.chat.id, message.from_user.id)


def _player_label(player: ChainPlayer, mention: bool = False) -> str:
    safe_first = html.escape(player.first_name or "Player")
    if mention:
        if player.username:
            return f"<b>{safe_first}</b> (@{html.escape(player.username)})"
        return f'<a href="tg://user?id={player.user_id}">{safe_first}</a>'
    return f"<b>{safe_first}</b>"


def _format_lobby_text(match: ChainMatch) -> str:
    mode_label, _, mode_desc = CHAIN_MODES[match.mode]
    host = match.players.get(match.host_id)
    host_name = _player_label(host) if host else f"<code>{match.host_id}</code>"

    player_lines = [
        f"{idx}. {_player_label(p)}"
        for idx, p in enumerate(match.players.values(), start=1)
    ]
    players_block = "\n".join(player_lines) if player_lines else "<i>None</i>"

    return (
        f"🔗 <b>CHAINWORD LOBBY</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🎮 <b>Mode:</b> {mode_label}\n"
        f"📝 <i>{mode_desc}</i>\n"
        f"👑 <b>Host:</b> {host_name}\n"
        f"⏱️ <b>Lobby Timer:</b> {CHAIN_LOBBY_TIMEOUT}s (Min {CHAIN_MIN_PLAYERS} players)\n\n"
        f"👥 <b>Players Joined ({len(match.players)}):</b>\n"
        f"{players_block}\n\n"
        f"Tap <b>✅ Join</b> or send <code>/join</code> to enter! (<code>/flee</code> to leave)"
    )


def _format_constraint_lines(match: ChainMatch) -> str:
    lines = [f"📏 Min Length: <b>{match.min_length}</b> letters"]
    if match.banned_letter:
        lines.append(f"🚫 Banned Letter: <b>{match.banned_letter}</b> (cannot appear)")
    if match.required_letter:
        lines.append(f"🎯 Required Letter: <b>{match.required_letter}</b> (must appear)")
    return "\n".join(lines)


async def _bg_save_chain_results(
    mode: str,
    participants: List[Dict[str, Any]],
    winner_ids: Set[int],
) -> None:
    try:
        await record_chainword_match_results(mode, participants, winner_ids)
    except Exception:
        logger.exception("Failed to persist ChainWord match results")


async def _edit_lobby_message_ordered(
    bot: Bot,
    match: ChainMatch,
    chat_id: int,
    lobby_msg_id: Optional[int],
    lobby_text: str,
    expected_seq: int,
) -> None:
    if not lobby_msg_id:
        return
    async with match.lobby_ui_lock:
        if not match.is_active or not match.is_lobby or match.lobby_render_seq != expected_seq:
            return
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=lobby_msg_id,
                text=lobby_text,
                reply_markup=get_chain_lobby_kb(chat_id),
                parse_mode="HTML",
            )
        except Exception:
            pass


# ==============================================================================
# LOCKED STATE TRANSITIONS & MESSAGE DELIVERY
# ==============================================================================

def _build_finalize_payload_locked(
    chat_id: int,
    match: ChainMatch,
    winner_ids: Set[int],
    reason_banner: str,
) -> Dict[str, Any]:
    """Computes summary snapshot and cleans up match state while holding match.lock."""
    mode = match.mode
    mode_label, _, _ = CHAIN_MODES[mode]
    participants = chain_engine.participants_snapshot(match)
    total_words = sum(p.words_played for p in match.players.values())
    rounds_played = match.round_num

    word_holders = [p for p in match.players.values() if p.longest_word]
    if word_holders:
        longest_holder = max(word_holders, key=lambda p: (len(p.longest_word), p.words_played))
        longest_word = html.escape(longest_holder.longest_word)
        longest_line = (
            f"<code>{longest_word}</code> "
            f"({len(longest_holder.longest_word)} letters • {_player_label(longest_holder)})"
        )
    else:
        longest_line = "—"

    if winner_ids:
        winner_names = ", ".join(
            _player_label(match.players[uid], mention=True)
            for uid in match.players
            if uid in winner_ids
        )
        header = (
            "🤝 <b>CHAINWORD VICTORY PODIUM (TIE)</b>\n"
            if len(winner_ids) > 1
            else "🏆 <b>CHAINWORD VICTORY PODIUM</b>\n"
        )
        winner_line = (
            f"🥇 <b>Co-Champions:</b> {winner_names}\n"
            if len(winner_ids) > 1
            else f"🥇 <b>Champion:</b> {winner_names}\n"
        )
    else:
        header = "💀 <b>CHAINWORD MATCH OVER</b>\n"
        winner_line = "🥇 <b>Champion:</b> None\n"

    ordered_players = sorted(
        match.players.values(),
        key=lambda x: (x.user_id in winner_ids, match.cumulative_lengths.get(x.user_id, 0), x.words_played),
        reverse=True,
    )
    summary_lines = []
    for idx, p in enumerate(ordered_players):
        if p.user_id in winner_ids:
            prefix = "🥇 "
        elif idx == 1 or (idx == 0 and not winner_ids):
            prefix = "🥈 "
        else:
            prefix = "• "
        extra = f" | Total Len: <code>{match.cumulative_lengths.get(p.user_id, 0)}</code>" if mode == "elimination" else ""
        best = f" | Best: <code>{html.escape(p.longest_word)}</code>" if p.longest_word else ""
        summary_lines.append(
            f"{prefix}{_player_label(p)} — <code>{p.words_played}</code> words{extra}{best}"
        )

    chain_engine.cleanup_match(chat_id)

    text = (
        f"{header}"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"{reason_banner}\n"
        f"{winner_line}"
        f"🎮 <b>Mode:</b> {mode_label}\n"
        f"🔗 <b>Total Words Chained:</b> <code>{total_words}</code> (<code>{rounds_played}</code> rounds)\n"
        f"📏 <b>Longest Word:</b> {longest_line}\n\n"
        f"📊 <b>Player Stats:</b>\n" + "\n".join(summary_lines) + "\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💡 Start a new match anytime with <code>/chain</code>!"
    )
    return {
        "text": text,
        "mode": mode,
        "participants": participants,
        "winner_ids": winner_ids,
    }


async def _deliver_finalize(chat_id: int, bot: Bot, payload: Dict[str, Any]) -> None:
    participants = payload["participants"]
    winner_ids = payload["winner_ids"]
    if participants and (winner_ids or any(p["words_played"] > 0 for p in participants)):
        asyncio.create_task(_bg_save_chain_results(payload["mode"], participants, winner_ids))
    try:
        await bot.send_message(
            chat_id=chat_id,
            text=payload["text"],
            reply_markup=get_chain_end_kb(payload["mode"]),
            parse_mode="HTML",
        )
    except Exception as exc:
        logger.warning("Failed sending ChainWord summary to %s: %s", chat_id, exc)


def _advance_state_locked(
    chat_id: int,
    match: ChainMatch,
    bot: Bot,
    start_first_turn: bool = False,
) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """
    Transitions turn/round state and arms the next timer while holding match.lock.
    Returns (round_banner, turn_prompt, finalize_payload).
    """
    if not match.is_active or match.is_lobby:
        return None, None, None

    round_banner: Optional[str] = None

    if not start_first_turn:
        while (
            match.current_turn_idx < len(match.turn_order)
            and not match.players[match.turn_order[match.current_turn_idx]].is_alive
        ):
            match.current_turn_idx += 1

        alive = match.alive_players
        if len(alive) <= 1:
            if len(alive) == 1:
                payload = _build_finalize_payload_locked(chat_id, match, {alive[0].user_id}, "Last player standing!")
            else:
                payload = _build_finalize_payload_locked(chat_id, match, set(), "No players remaining.")
            return None, None, payload

        if match.current_turn_idx >= len(match.turn_order):
            if match.mode == "elimination":
                alive_ids = [p.user_id for p in alive]
                min_len = min(match.cumulative_lengths.get(uid, 0) for uid in alive_ids)
                max_len = max(match.cumulative_lengths.get(uid, 0) for uid in alive_ids)
                lowest = [uid for uid in alive_ids if match.cumulative_lengths.get(uid, 0) == min_len]

                board_lines = "\n".join(
                    f"• {_player_label(match.players[uid])}: <code>{match.cumulative_lengths.get(uid, 0)}</code> letters"
                    for uid in sorted(
                        alive_ids,
                        key=lambda u: match.cumulative_lengths.get(u, 0),
                        reverse=True,
                    )
                )

                if len(lowest) == len(alive_ids):
                    total_words = sum(p.words_played for p in match.players.values())
                    if max_len == 0 and total_words == 0:
                        payload = _build_finalize_payload_locked(chat_id, match, set(), "Round 1 ended with 0 words played.")
                    else:
                        payload = _build_finalize_payload_locked(
                            chat_id,
                            match,
                            set(alive_ids),
                            f"🤝 All remaining players tied at <code>{min_len}</code> letters!\n{board_lines}",
                        )
                    return None, None, payload

                elim_names = []
                for uid in lowest:
                    match.players[uid].is_alive = False
                    elim_names.append(_player_label(match.players[uid]))
                survivors = [uid for uid in alive_ids if uid not in lowest]
                elim_block = (
                    f"📉 <b>ROUND {match.round_num} ELIMINATION</b>\n"
                    f"{board_lines}\n\n"
                    f"❌ Eliminated (lowest: <code>{min_len}</code>): {', '.join(elim_names)}"
                )
                if len(survivors) == 1:
                    payload = _build_finalize_payload_locked(chat_id, match, {survivors[0]}, elim_block)
                    return None, None, payload

                match.round_num += 1
                match.turn_order = survivors
                match.current_turn_idx = 0
                round_banner = f"{elim_block}\n\n➡️ <b>Round {match.round_num}</b> begins!"
            else:
                survivors = [uid for uid in match.turn_order if match.players[uid].is_alive]
                if len(survivors) <= 1:
                    if len(survivors) == 1:
                        payload = _build_finalize_payload_locked(chat_id, match, {survivors[0]}, "Last player standing!")
                    else:
                        payload = _build_finalize_payload_locked(chat_id, match, set(), "No survivors remaining.")
                    return None, None, payload

                match.round_num += 1
                match.turn_order = survivors
                match.current_turn_idx = 0
                chain_engine.prepare_round_constraints(match)
                round_banner = (
                    f"🔔 <b>ROUND {match.round_num} START!</b>\n"
                    f"{_format_constraint_lines(match)}"
                )

        chain_engine.prepare_turn_constraints(match)

    uid = match.current_player_id
    if uid is None:
        payload = _build_finalize_payload_locked(chat_id, match, set(), "Match ended.")
        return round_banner, None, payload

    player = match.players[uid]
    match.turn_token += 1
    token = match.turn_token
    needed_start = match.current_word[-1]
    mode_label, _, _ = CHAIN_MODES[match.mode]

    chaos_note = "⚡ <b>Chaos Constraint Rolled!</b>\n" if match.mode == "chaos" else ""
    turn_prompt = (
        f"🔗 <b>CHAINWORD</b> • {mode_label} • <b>Round {match.round_num}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Turn:</b> {_player_label(player, mention=True)}\n"
        f"🔤 <b>Current Word:</b> <code>{match.current_word}</code>\n"
        f"➡️ Next word must start with: <b>{needed_start}</b>\n"
        f"{chaos_note}"
        f"{_format_constraint_lines(match)}\n"
        f"⏱️ <b>{match.turn_time_limit} seconds</b>"
    )
    match.timer_task = asyncio.create_task(
        _turn_timeout_task(chat_id, uid, token, match.turn_time_limit, bot)
    )
    return round_banner, turn_prompt, None


async def _deliver_transition_messages(
    chat_id: int,
    bot: Bot,
    round_banner: Optional[str],
    turn_prompt: Optional[str],
    finalize_payload: Optional[Dict[str, Any]],
) -> None:
    if round_banner:
        try:
            await bot.send_message(chat_id=chat_id, text=round_banner, parse_mode="HTML")
        except Exception:
            pass

    if finalize_payload is not None:
        await _deliver_finalize(chat_id, bot, finalize_payload)
        return

    if turn_prompt:
        try:
            await bot.send_message(chat_id=chat_id, text=turn_prompt, parse_mode="HTML")
        except Exception as exc:
            logger.warning("Failed sending ChainWord turn prompt to %s: %s", chat_id, exc)


async def _turn_timeout_task(
    chat_id: int,
    player_id: int,
    expected_token: int,
    duration: int,
    bot: Bot,
) -> None:
    try:
        await asyncio.sleep(duration)
    except asyncio.CancelledError:
        return

    match = chain_engine.get_match(chat_id)
    if not match:
        return

    announcement: Optional[str] = None
    round_banner: Optional[str] = None
    turn_prompt: Optional[str] = None
    finalize_payload: Optional[Dict[str, Any]] = None

    async with match.lock:
        if not match.is_active or match.is_lobby or match.turn_token != expected_token:
            return

        match.turn_token += 1
        player = match.players.get(player_id)
        pname = _player_label(player) if player else f"<code>{player_id}</code>"

        if match.mode == "elimination":
            announcement = f"⏰ <b>TIME'S UP!</b> {pname} missed their turn (<code>+0</code> letters)."
        else:
            if player:
                player.is_alive = False
            announcement = f"⏰ <b>TIME'S UP!</b> {pname} ran out of time and was <b>ELIMINATED</b>!"

        match.current_turn_idx += 1

        if match.mode != "elimination":
            alive = match.alive_players
            if len(alive) == 1:
                finalize_payload = _build_finalize_payload_locked(chat_id, match, {alive[0].user_id}, "Last player standing!")
            elif len(alive) == 0:
                finalize_payload = _build_finalize_payload_locked(chat_id, match, set(), "Everyone was eliminated!")

        if finalize_payload is None:
            round_banner, turn_prompt, finalize_payload = _advance_state_locked(chat_id, match, bot)

    if announcement:
        try:
            await bot.send_message(chat_id=chat_id, text=announcement, parse_mode="HTML")
        except Exception:
            pass

    await _deliver_transition_messages(chat_id, bot, round_banner, turn_prompt, finalize_payload)


def _begin_and_prepare_locked(
    chat_id: int,
    match: ChainMatch,
    bot: Bot,
) -> Tuple[bool, Optional[str], Optional[str], Optional[str], Optional[str]]:
    """
    Starts match and prepares the first turn prompt + timer while holding match.lock.
    Returns (ok, error_msg, start_banner, first_turn_prompt, lobby_close_text).
    """
    ok, err = chain_engine.begin_match(match)
    if not ok:
        chain_engine.cleanup_match(chat_id)
        return False, err, None, None, f"❌ <b>Lobby Closed:</b> {html.escape(err)}"

    mode_label, time_limit, _ = CHAIN_MODES[match.mode]
    order_text = " → ".join(_player_label(match.players[uid]) for uid in match.turn_order)
    start_word = match.current_word
    start_banner = (
        f"🚀 <b>CHAINWORD MATCH STARTED!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🎮 <b>Mode:</b> {mode_label} ({time_limit}s/turn)\n"
        f"🏁 <b>Starting Word:</b> <code>{start_word}</code>\n"
        f"👥 <b>Turn Order:</b> {order_text}"
    )
    _, turn_prompt, _ = _advance_state_locked(chat_id, match, bot, start_first_turn=True)
    return True, None, start_banner, turn_prompt, None


async def _deliver_match_start(
    chat_id: int,
    bot: Bot,
    lobby_msg: Optional[Message],
    lobby_msg_id: Optional[int],
    ok: bool,
    start_banner: Optional[str],
    turn_prompt: Optional[str],
    close_text: Optional[str],
) -> None:
    if not ok:
        if lobby_msg:
            await safe_edit_text(lobby_msg, close_text or "❌ Lobby closed.", reply_markup=None, parse_mode="HTML")
        elif lobby_msg_id:
            try:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=lobby_msg_id,
                    text=close_text or "❌ Lobby closed.",
                    reply_markup=None,
                    parse_mode="HTML",
                )
            except Exception:
                await bot.send_message(chat_id=chat_id, text=close_text or "❌ Lobby closed.", parse_mode="HTML")
        else:
            await bot.send_message(chat_id=chat_id, text=close_text or "❌ Lobby closed.", parse_mode="HTML")
        return

    if lobby_msg:
        await safe_edit_reply_markup(lobby_msg, reply_markup=None)
    elif lobby_msg_id:
        try:
            await bot.edit_message_reply_markup(chat_id=chat_id, message_id=lobby_msg_id, reply_markup=None)
        except Exception:
            pass

    if start_banner:
        await bot.send_message(chat_id=chat_id, text=start_banner, parse_mode="HTML")
    if turn_prompt:
        await bot.send_message(chat_id=chat_id, text=turn_prompt, parse_mode="HTML")


async def _lobby_timeout_task(chat_id: int, match: ChainMatch, bot: Bot) -> None:
    try:
        await asyncio.sleep(CHAIN_LOBBY_TIMEOUT)
    except asyncio.CancelledError:
        return

    if chain_engine.get_match(chat_id) is not match:
        return

    expired = False
    lobby_msg_id: Optional[int] = None
    start_result: Optional[Tuple[bool, Optional[str], Optional[str], Optional[str], Optional[str]]] = None

    async with match.lock:
        if chain_engine.get_match(chat_id) is not match or not match.is_lobby or not match.is_active:
            return
        lobby_msg_id = match.lobby_message_id
        if len(match.players) < CHAIN_MIN_PLAYERS:
            expired = True
            chain_engine.cleanup_match(chat_id)
        else:
            start_result = _begin_and_prepare_locked(chat_id, match, bot)

    if expired:
        expired_text = f"⌛ <b>ChainWord lobby expired</b> (fewer than {CHAIN_MIN_PLAYERS} players joined)."
        if lobby_msg_id:
            try:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=lobby_msg_id,
                    text=expired_text,
                    reply_markup=None,
                    parse_mode="HTML",
                )
                return
            except Exception:
                pass
        await bot.send_message(chat_id=chat_id, text=expired_text, parse_mode="HTML")
        return

    if start_result is not None:
        ok, _, start_banner, turn_prompt, close_text = start_result
        await _deliver_match_start(
            chat_id,
            bot,
            lobby_msg=None,
            lobby_msg_id=lobby_msg_id,
            ok=ok,
            start_banner=start_banner,
            turn_prompt=turn_prompt,
            close_text=close_text,
        )


# ==============================================================================
# COMMANDS & CALLBACKS (/chain, /join, /flee, /cancelchain, /chainstats)
# ==============================================================================

@chainword_router.message(Command("chain"))
async def cmd_chain(message: Message) -> None:
    if await guard_maintenance(message):
        return
    if message.chat.type == ChatType.PRIVATE:
        await message.answer(
            "🔗 <b>ChainWord</b> is a group multiplayer game!\n"
            "Add me to a group and run <code>/chain</code> to play.",
            parse_mode="HTML",
        )
        return

    if not CHAIN_WORDS:
        await message.answer(
            "⚠️ ChainWord dictionary is not loaded yet. Please try again shortly.",
            parse_mode="HTML",
        )
        return

    chat_id = message.chat.id
    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await message.answer(format_chat_busy_message(active_game), parse_mode="HTML")
            return

    await message.answer(
        "🔗 <b>CHAINWORD — SELECT GAME MODE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🔥 <b>Classic</b> — 20s • Min length +1 every round\n"
        "📏 <b>Elimination</b> — 20s • Longest words win; lowest total eliminated\n"
        "🚫 <b>Banned Letter</b> — 20s • Random forbidden letter each round\n"
        "🎯 <b>Required Letter</b> — 20s • Random required letter each round\n"
        "⚡ <b>Chaos Mode</b> — 15s • Random constraint every single turn",
        reply_markup=get_chain_mode_kb(),
        parse_mode="HTML",
    )


@chainword_router.callback_query(F.data.startswith("chain_mode_"))
async def on_chain_mode_select(callback: CallbackQuery) -> None:
    if not callback.message or not callback.from_user:
        asyncio.create_task(safe_callback_answer(callback))
        return

    mode = (callback.data or "").removeprefix("chain_mode_")
    if mode == "cancel":
        asyncio.create_task(safe_callback_answer(callback))
        await safe_edit_text(callback.message, "❌ ChainWord setup cancelled.", reply_markup=None, parse_mode="HTML")
        return

    if await guard_maintenance(callback):
        return
    asyncio.create_task(safe_callback_answer(callback))

    if mode not in CHAIN_MODES:
        return

    if callback.message.chat.type == ChatType.PRIVATE:
        await safe_edit_text(
            callback.message,
            "🔗 ChainWord must be played inside a group chat!",
            reply_markup=None,
            parse_mode="HTML",
        )
        return

    if not CHAIN_WORDS:
        await safe_edit_text(
            callback.message,
            "⚠️ ChainWord dictionary is not loaded yet.",
            reply_markup=None,
            parse_mode="HTML",
        )
        return

    chat_id = callback.message.chat.id
    user = callback.from_user

    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await safe_edit_text(
                callback.message,
                format_chat_busy_message(active_game),
                reply_markup=None,
                parse_mode="HTML",
            )
            return

        match = chain_engine.create_lobby(
            chat_id=chat_id,
            host_id=user.id,
            host_username=user.username,
            host_first_name=user.first_name or "Player",
            mode=mode,
        )
        if not match:
            return

        match.lobby_message_id = callback.message.message_id
        match.lobby_task = asyncio.create_task(_lobby_timeout_task(chat_id, match, callback.bot))
        lobby_text = _format_lobby_text(match)

    await safe_edit_text(
        callback.message,
        lobby_text,
        reply_markup=get_chain_lobby_kb(chat_id),
        parse_mode="HTML",
    )


@chainword_router.callback_query(F.data.startswith("chain_replay_"))
async def on_chain_replay(callback: CallbackQuery) -> None:
    if not callback.message or not callback.from_user:
        asyncio.create_task(safe_callback_answer(callback))
        return
    if await guard_maintenance(callback):
        return
    asyncio.create_task(safe_callback_answer(callback))

    mode = (callback.data or "").removeprefix("chain_replay_")
    if mode not in CHAIN_MODES:
        return
    if callback.message.chat.type == ChatType.PRIVATE:
        await callback.message.answer("🔗 ChainWord must be played inside a group chat!", parse_mode="HTML")
        return
    if not CHAIN_WORDS:
        await callback.message.answer("⚠️ ChainWord dictionary is not loaded yet.", parse_mode="HTML")
        return

    chat_id = callback.message.chat.id
    user = callback.from_user

    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await callback.message.answer(format_chat_busy_message(active_game), parse_mode="HTML")
            return

        match = chain_engine.create_lobby(
            chat_id=chat_id,
            host_id=user.id,
            host_username=user.username,
            host_first_name=user.first_name or "Player",
            mode=mode,
        )
        if not match:
            return
        lobby_text = _format_lobby_text(match)

    await safe_edit_reply_markup(callback.message, reply_markup=None)
    lobby_msg = await callback.message.answer(
        lobby_text,
        reply_markup=get_chain_lobby_kb(chat_id),
        parse_mode="HTML",
    )
    async with match.lock:
        if match.is_active and match.is_lobby:
            match.lobby_message_id = lobby_msg.message_id
            match.lobby_task = asyncio.create_task(_lobby_timeout_task(chat_id, match, callback.bot))


@chainword_router.callback_query(F.data == "chain_all_modes")
async def on_chain_all_modes(callback: CallbackQuery) -> None:
    if not callback.message or not callback.from_user:
        asyncio.create_task(safe_callback_answer(callback))
        return
    if await guard_maintenance(callback):
        return
    asyncio.create_task(safe_callback_answer(callback))

    if callback.message.chat.type == ChatType.PRIVATE:
        await callback.message.answer("🔗 ChainWord must be played inside a group chat!", parse_mode="HTML")
        return
    if not CHAIN_WORDS:
        await callback.message.answer("⚠️ ChainWord dictionary is not loaded yet.", parse_mode="HTML")
        return

    chat_id = callback.message.chat.id
    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await callback.message.answer(format_chat_busy_message(active_game), parse_mode="HTML")
            return

    await safe_edit_reply_markup(callback.message, reply_markup=None)
    await callback.message.answer(
        "🔗 <b>CHAINWORD — SELECT GAME MODE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🔥 <b>Classic</b> — 20s • Min length +1 every round\n"
        "📏 <b>Elimination</b> — 20s • Longest words win; lowest total eliminated\n"
        "🚫 <b>Banned Letter</b> — 20s • Random forbidden letter each round\n"
        "🎯 <b>Required Letter</b> — 20s • Random required letter each round\n"
        "⚡ <b>Chaos Mode</b> — 15s • Random constraint every single turn",
        reply_markup=get_chain_mode_kb(),
        parse_mode="HTML",
    )


@chainword_router.callback_query(F.data.startswith(("chain_join_", "chain_start_", "chain_cancel_")))
async def on_chain_lobby_action(callback: CallbackQuery) -> None:
    if not callback.message or not callback.from_user:
        asyncio.create_task(safe_callback_answer(callback))
        return

    parts = (callback.data or "").split("_")
    if len(parts) != 3:
        asyncio.create_task(safe_callback_answer(callback))
        return
    action = parts[1]
    if action in ("join", "start") and await guard_maintenance(callback):
        return
    asyncio.create_task(safe_callback_answer(callback))
    chat_id = int(parts[2])
    user = callback.from_user

    match = chain_engine.get_match(chat_id)
    if not match or not match.is_active:
        await safe_edit_reply_markup(callback.message, reply_markup=None)
        return

    if action == "join":
        async with match.lock:
            ok, _ = chain_engine.join_lobby(
                chat_id, user.id, user.username, user.first_name or "Player"
            )
            if not ok:
                return
            lobby_text = _format_lobby_text(match)
            seq = match.lobby_render_seq
            lobby_msg_id = match.lobby_message_id or callback.message.message_id

        await _edit_lobby_message_ordered(
            callback.bot, match, chat_id, lobby_msg_id, lobby_text, seq
        )
        return

    if action == "start":
        is_admin = await is_admin_or_owner(user.id)
        start_result: Optional[Tuple[bool, Optional[str], Optional[str], Optional[str], Optional[str]]] = None
        err_reply: Optional[str] = None

        async with match.lock:
            if not match.is_active or not match.is_lobby:
                return
            if user.id != match.host_id and not is_admin:
                err_reply = "⚠️ Only the lobby host or an admin can start early."
            elif len(match.players) < CHAIN_MIN_PLAYERS:
                err_reply = f"⚠️ Need at least <b>{CHAIN_MIN_PLAYERS} players</b> to start!"
            else:
                start_result = _begin_and_prepare_locked(chat_id, match, callback.bot)

        if err_reply:
            await callback.message.answer(err_reply, parse_mode="HTML")
            return

        if start_result is not None:
            ok, _, start_banner, turn_prompt, close_text = start_result
            await _deliver_match_start(
                chat_id,
                callback.bot,
                lobby_msg=callback.message,
                lobby_msg_id=callback.message.message_id,
                ok=ok,
                start_banner=start_banner,
                turn_prompt=turn_prompt,
                close_text=close_text,
            )
        return

    if action == "cancel":
        is_admin = await is_admin_or_owner(user.id)
        async with match.lock:
            if not match.is_active:
                return
            if user.id != match.host_id and not is_admin:
                unauthorized = True
            else:
                unauthorized = False
                chain_engine.cleanup_match(chat_id)

        if unauthorized:
            await callback.message.answer("⚠️ Only the host or an admin can cancel this lobby.")
            return
        await safe_edit_text(
            callback.message,
            "🛑 <b>ChainWord lobby cancelled.</b>",
            reply_markup=None,
            parse_mode="HTML",
        )


@chainword_router.message(Command("join"))
async def cmd_join(message: Message) -> None:
    if await guard_maintenance(message):
        return
    if message.chat.type == ChatType.PRIVATE or not message.from_user:
        return

    chat_id = message.chat.id
    user = message.from_user
    match = chain_engine.get_match(chat_id)
    if not match or not match.is_active:
        await message.answer("⚠️ No active ChainWord lobby in this group. Start one with <code>/chain</code>!", parse_mode="HTML")
        return

    async with match.lock:
        ok, err = chain_engine.join_lobby(
            chat_id, user.id, user.username, user.first_name or "Player"
        )
        if not ok:
            await message.reply(f"⚠️ {html.escape(err)}")
            return
        lobby_text = _format_lobby_text(match)
        lobby_msg_id = match.lobby_message_id
        seq = match.lobby_render_seq

    await _edit_lobby_message_ordered(
        message.bot, match, chat_id, lobby_msg_id, lobby_text, seq
    )
    await message.reply(f"✅ <b>{html.escape(user.first_name or 'Player')}</b> joined the ChainWord lobby!", parse_mode="HTML")


async def _remove_or_forfeit_player(
    chat_id: int,
    user_id: int,
    display_name: str,
    bot: Bot,
    reason_verb: str = "left",
    reply_target: Optional[Message] = None,
) -> bool:
    """
    Shared locked removal for /flee and group chat_member departures.
    Returns True if the player was in the active lobby/match and handled.
    """
    match = chain_engine.get_match(chat_id)
    if not match or not match.is_active or user_id not in match.players:
        return False

    safe_name = html.escape(display_name or "Player")

    if match.is_lobby:
        lobby_msg_id: Optional[int] = None
        new_lobby_text: Optional[str] = None
        lobby_closed = False
        seq = 0

        async with match.lock:
            if not match.is_active or not match.is_lobby or user_id not in match.players:
                return False
            lobby_msg_id = match.lobby_message_id
            del match.players[user_id]
            match.cumulative_lengths.pop(user_id, None)
            match.lobby_render_seq += 1
            seq = match.lobby_render_seq

            if not match.players:
                lobby_closed = True
                chain_engine.cleanup_match(chat_id)
            else:
                if match.host_id == user_id:
                    match.host_id = next(iter(match.players.keys()))
                new_lobby_text = _format_lobby_text(match)

        if lobby_closed:
            if lobby_msg_id:
                try:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=lobby_msg_id,
                        text="🛑 <b>ChainWord lobby closed</b> (all players left).",
                        reply_markup=None,
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
            msg_text = f"👋 <b>{safe_name}</b> {reason_verb}. Lobby closed."
            if reply_target:
                await reply_target.reply(msg_text, parse_mode="HTML")
            else:
                await bot.send_message(chat_id=chat_id, text=msg_text, parse_mode="HTML")
            return True

        if new_lobby_text:
            await _edit_lobby_message_ordered(bot, match, chat_id, lobby_msg_id, new_lobby_text, seq)

        msg_text = f"👋 <b>{safe_name}</b> {reason_verb} the ChainWord lobby."
        if reply_target:
            await reply_target.reply(msg_text, parse_mode="HTML")
        else:
            await bot.send_message(chat_id=chat_id, text=msg_text, parse_mode="HTML")
        return True

    # Running match forfeit / removal
    was_active_turn = False
    already_eliminated = False
    round_banner: Optional[str] = None
    turn_prompt: Optional[str] = None
    finalize_payload: Optional[Dict[str, Any]] = None

    async with match.lock:
        if not match.is_active or match.is_lobby:
            return False
        player = match.players.get(user_id)
        if not player or not player.is_alive:
            already_eliminated = True
        else:
            player.is_alive = False
            if match.current_player_id == user_id:
                was_active_turn = True
                current_task = asyncio.current_task()
                if match.timer_task and not match.timer_task.done() and match.timer_task != current_task:
                    match.timer_task.cancel()
                match.turn_token += 1
                match.current_turn_idx += 1

            alive = match.alive_players
            if len(alive) == 1:
                finalize_payload = _build_finalize_payload_locked(
                    chat_id, match, {alive[0].user_id}, f"🏳️ {safe_name} {reason_verb} the match!"
                )
            elif len(alive) == 0:
                finalize_payload = _build_finalize_payload_locked(
                    chat_id, match, set(), "All players left the match."
                )
            elif was_active_turn:
                round_banner, turn_prompt, finalize_payload = _advance_state_locked(chat_id, match, bot)

    if already_eliminated:
        if reply_target:
            await reply_target.reply("⚠️ You are already eliminated from this match.")
        return True

    notice = f"🏳️ <b>{safe_name}</b> {reason_verb} and was eliminated!"
    if reply_target:
        await reply_target.reply(notice, parse_mode="HTML")
    else:
        await bot.send_message(chat_id=chat_id, text=notice, parse_mode="HTML")

    await _deliver_transition_messages(chat_id, bot, round_banner, turn_prompt, finalize_payload)
    return True


@chainword_router.message(Command("flee"))
async def cmd_flee(message: Message) -> None:
    if message.chat.type == ChatType.PRIVATE or not message.from_user:
        return

    handled = await _remove_or_forfeit_player(
        chat_id=message.chat.id,
        user_id=message.from_user.id,
        display_name=message.from_user.first_name or "Player",
        bot=message.bot,
        reason_verb="fled",
        reply_target=message,
    )
    if not handled:
        await message.reply("⚠️ You are not in an active ChainWord lobby or match.")


@chainword_router.chat_member(ChatMemberUpdatedFilter(IS_MEMBER >> IS_NOT_MEMBER))
async def on_chain_member_left(event: ChatMemberUpdated) -> None:
    user = event.new_chat_member.user
    if not user or user.is_bot:
        return
    await _remove_or_forfeit_player(
        chat_id=event.chat.id,
        user_id=user.id,
        display_name=user.first_name or "Player",
        bot=event.bot,
        reason_verb="left the group",
        reply_target=None,
    )


@chainword_router.message(Command("cancelchain"))
async def cmd_cancelchain(message: Message) -> None:
    if message.chat.type == ChatType.PRIVATE or not message.from_user:
        return

    chat_id = message.chat.id
    user = message.from_user
    match = chain_engine.get_match(chat_id)
    if not match or not match.is_active:
        await message.answer("⚠️ No active ChainWord lobby or match in this chat.")
        return

    is_admin = await is_admin_or_owner(user.id)
    lobby_msg_id: Optional[int] = None
    unauthorized = False

    async with match.lock:
        if not match.is_active:
            return
        if user.id != match.host_id and not is_admin:
            unauthorized = True
        else:
            lobby_msg_id = match.lobby_message_id if match.is_lobby else None
            chain_engine.cleanup_match(chat_id)

    if unauthorized:
        await message.answer("⚠️ Only the host or a bot admin can cancel the ChainWord match.")
        return

    if lobby_msg_id:
        try:
            await message.bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=lobby_msg_id,
                reply_markup=None,
            )
        except Exception:
            pass

    await message.answer("🛑 <b>ChainWord match cancelled.</b>", parse_mode="HTML")


# ==============================================================================
# ACTIVE TURN WORD SUBMISSION
# ==============================================================================

@chainword_router.message(F.text & ~F.text.startswith("/"), _ActiveChainTurnFilter())
async def handle_chain_word_input(message: Message) -> None:
    if not message.from_user or not message.text:
        return

    chat_id = message.chat.id
    user_id = message.from_user.id
    match = chain_engine.get_match(chat_id)
    if not match or not match.is_active or match.is_lobby:
        return

    ok = False
    err_msg = ""
    accepted_word = ""
    player_name = ""
    cum_len = 0
    is_elim = False
    round_banner: Optional[str] = None
    turn_prompt: Optional[str] = None
    finalize_payload: Optional[Dict[str, Any]] = None

    async with match.lock:
        if not match.is_active or match.is_lobby or match.current_player_id != user_id:
            return
        ok, info = chain_engine.validate_and_apply_word(match, user_id, message.text)
        if not ok:
            err_msg = info
        else:
            accepted_word = info
            player_name = _player_label(match.players[user_id])
            cum_len = match.cumulative_lengths.get(user_id, 0)
            is_elim = match.mode == "elimination"
            round_banner, turn_prompt, finalize_payload = _advance_state_locked(
                chat_id, match, message.bot
            )

    if not ok:
        await message.reply(err_msg, parse_mode="HTML")
        return

    extra = f" • Total: <code>{cum_len}</code>" if is_elim else ""
    await message.reply(
        f"✅ {player_name} played <code>{accepted_word}</code> (<code>{len(accepted_word)}</code> letters{extra})!",
        parse_mode="HTML",
    )
    await _deliver_transition_messages(chat_id, message.bot, round_banner, turn_prompt, finalize_payload)


# ==============================================================================
# STANDALONE /chainstats COMMAND (Isolated from /profile & /leaderboard)
# ==============================================================================

@chainword_router.message(Command("chainstats"))
async def cmd_chainstats(message: Message) -> None:
    parts = message.text.split(maxsplit=1) if message.text else []
    arg = parts[1].strip() if len(parts) > 1 else None

    if message.reply_to_message and message.reply_to_message.from_user:
        replied = message.reply_to_message.from_user
        target_id = replied.id
        display_name = (
            f"{replied.first_name} (@{replied.username})"
            if replied.first_name and replied.username
            else (replied.first_name or f"@{replied.username}" if replied.username else f"User_{target_id}")
        )
    elif arg:
        found = await find_user_by_target(arg)
        if not found:
            await message.answer(
                f"❌ User <code>{html.escape(arg)}</code> not found.",
                parse_mode="HTML",
            )
            return
        target_id = int(found["user_id"])
        uname = found.get("username")
        fname = found.get("first_name")
        if fname and uname:
            display_name = f"{fname} (@{uname})"
        elif fname:
            display_name = fname
        elif uname:
            display_name = f"@{uname}"
        else:
            display_name = f"User_{target_id}"
    else:
        caller = message.from_user
        if not caller:
            return
        target_id = caller.id
        display_name = (
            f"{caller.first_name} (@{caller.username})"
            if caller.first_name and caller.username
            else (caller.first_name or f"@{caller.username}" if caller.username else f"User_{target_id}")
        )

    stats = await get_chainword_stats(target_id)
    if not stats:
        stats = {
            "classic_played": 0, "classic_wins": 0,
            "elim_played": 0, "elim_wins": 0,
            "banned_played": 0, "banned_wins": 0,
            "required_played": 0, "required_wins": 0,
            "chaos_played": 0, "chaos_wins": 0,
            "words_played": 0, "longest_word": "",
        }
    else:
        fname = stats.get("first_name")
        uname = stats.get("username")
        if fname and uname:
            display_name = f"{fname} (@{uname})"
        elif fname:
            display_name = fname
        elif uname:
            display_name = f"@{uname}"

    cp, cw = int(stats["classic_played"]), int(stats["classic_wins"])
    ep, ew = int(stats["elim_played"]), int(stats["elim_wins"])
    bp, bw = int(stats["banned_played"]), int(stats["banned_wins"])
    rp, rw = int(stats["required_played"]), int(stats["required_wins"])
    xp, xw = int(stats["chaos_played"]), int(stats["chaos_wins"])

    total_played = cp + ep + bp + rp + xp
    total_wins = cw + ew + bw + rw + xw
    win_rate = f"{(total_wins / total_played * 100):.1f}%" if total_played > 0 else "0.0%"
    words_played = int(stats["words_played"])
    longest_word = (stats.get("longest_word") or "").strip() or "—"

    text = (
        f"🔗 <b>CHAINWORD STATS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Player:</b> {html.escape(display_name)}\n\n"
        f"🎮 <b>Matches Played:</b> <code>{total_played:,}</code>\n"
        f"🏆 <b>Total Wins:</b> <code>{total_wins:,}</code> (<b>{win_rate}</b>)\n"
        f"🔤 <b>Valid Words Played:</b> <code>{words_played:,}</code>\n"
        f"📏 <b>Longest Word:</b> <code>{html.escape(longest_word)}</code>\n\n"
        f"📊 <b>Mode Breakdown (Played | Wins):</b>\n"
        f"• 🔥 <b>Classic:</b> <code>{cp} | {cw}</code>\n"
        f"• 📏 <b>Elimination:</b> <code>{ep} | {ew}</code>\n"
        f"• 🚫 <b>Banned Letter:</b> <code>{bp} | {bw}</code>\n"
        f"• 🎯 <b>Required Letter:</b> <code>{rp} | {rw}</code>\n"
        f"• ⚡ <b>Chaos Mode:</b> <code>{xp} | {xw}</code>"
    )
    await message.answer(text, parse_mode="HTML")
