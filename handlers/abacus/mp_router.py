"""
handlers/abacus/mp_router.py
----------------------------
Isolated aiogram Router for Abacus Battle Royale (multiplayer rooms).
Handles /room, /cancelroom, /leaveroom, mp_* callbacks, and turn answers.
"""

import html
import time
import asyncio
import logging
from typing import Any, Dict, Optional
from aiogram import Router, F, Bot
from aiogram.enums import ChatType
from aiogram.filters import Command, BaseFilter
from aiogram.types import Message, CallbackQuery, User

from game_settings import (
    ABACUS_LEVEL_SPECS,
    ABACUS_CLASSIC_MAX_ROUND,
    ABACUS_MP_MIN_PLAYERS,
    ABACUS_MP_CHAMPS_BONUS_MULT,
    ABACUS_MP_TIE_BONUS_MULT,
    MAINTENANCE_MESSAGE,
)
from middlewares.access import guard_maintenance, is_blocked_by_maintenance
from database.abacus_repo import (
    record_correct_answer,
    record_mp_match_played,
    record_mp_match_win,
)
from database.common_repo import is_admin_or_owner
from handlers.abacus.math_engine import generate_question
from handlers.abacus.multiplayer_mgr import abacus_mp_manager, RoomPlayer, RoomTurn
from keyboards.abacus_kb import get_room_lobby_kb, get_mp_restart_kb
from utils.chat_lock import (
    check_chat_game_available,
    format_chat_busy_message,
    get_chat_start_lock,
)
from utils.telegram_helpers import (
    safe_callback_answer,
    safe_edit_text,
    safe_edit_reply_markup,
)
from utils.ttl_cache import invalidate_abacus_caches

logger = logging.getLogger(__name__)
abacus_mp_router = Router(name="abacus_mp")

# Per-chat match tracking for Battle Royale podium stats (rounds survived, fastest solve, XP earned).
_mp_match_stats: Dict[int, Dict[int, Dict[str, Any]]] = {}


def _get_fastest_solve_summary(room, stats_map: Dict[int, Dict[str, Any]]) -> str:
    best_time: Optional[float] = None
    best_player: Optional[RoomPlayer] = None
    for p in room.players.values():
        t = stats_map.get(p.user_id, {}).get("fastest_solve")
        if t is not None and (best_time is None or float(t) < best_time):
            best_time = float(t)
            best_player = p
    if best_time is None or best_player is None:
        return "—"
    return f"<code>{best_time:.2f}s</code> ({_player_name_html(best_player)})"


async def _bg_record_mp_played(players_info: list[tuple[int, str]]) -> None:
    for uid, uname in players_info:
        try:
            await record_mp_match_played(uid, uname)
            invalidate_abacus_caches(uid)
        except Exception:
            logger.exception("Background record_mp_match_played failed for user %s", uid)


async def _bg_record_mp_answer(user_id: int, username: str, xp_gain: int) -> None:
    try:
        await record_correct_answer(user_id, username, xp_gain)
        invalidate_abacus_caches(user_id)
    except Exception:
        logger.exception("Background record_correct_answer failed for user %s", user_id)


async def _bg_record_mp_winner(winners_info: list[tuple[int, str]], bonus_xp: int) -> None:
    for uid, uname in winners_info:
        try:
            await record_correct_answer(uid, uname, bonus_xp)
            await record_mp_match_win(uid, uname)
            invalidate_abacus_caches(uid)
        except Exception:
            logger.exception("Background MP winner recording failed for user %s", uid)


def _parse_int_answer(text: str | None) -> int | None:
    if not text:
        return None
    clean = text.strip().replace("−", "-").replace("—", "-").replace("–", "-")
    try:
        return int(clean)
    except ValueError:
        return None


class _ActiveMPRoomFilter(BaseFilter):
    """Matches only when the chat has a started Battle Royale room and text is an integer."""

    async def __call__(self, message: Message) -> bool:
        room = abacus_mp_manager.get_room(message.chat.id)
        if not room or not room.is_started:
            return False
        return _parse_int_answer(message.text) is not None


def _player_name_html(player: RoomPlayer) -> str:
    return html.escape(player.first_name or "Player")


def _player_tag_html(player: RoomPlayer) -> str:
    safe_first = html.escape(player.first_name or "Player")
    if player.username:
        return f"<b>{safe_first}</b> (@{html.escape(player.username)})"
    return f'<a href="tg://user?id={player.user_id}"><b>{safe_first}</b></a>'


def _player_db_name(player: RoomPlayer) -> str:
    return player.username or player.first_name


async def create_room_flow(bot: Bot, chat_id: int, chat_type: str, user: User) -> None:
    """Shared helper to create a Battle Royale lobby from /room, /game, or rehost."""
    if await is_blocked_by_maintenance(user.id):
        await bot.send_message(chat_id=chat_id, text=MAINTENANCE_MESSAGE, parse_mode="HTML")
        return
    if chat_type == ChatType.PRIVATE:
        await bot.send_message(
            chat_id=chat_id,
            text="Room mode is only available in group chats! Add me to a group and run <code>/game</code> or <code>/room</code>.",
            parse_mode="HTML",
        )
        return

    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await bot.send_message(
                chat_id=chat_id,
                text=format_chat_busy_message(active_game),
                parse_mode="HTML",
            )
            return

        if user.id in abacus_mp_manager.user_to_room:
            await bot.send_message(
                chat_id=chat_id,
                text="⚠️ You are already in an active Battle Royale room!",
            )
            return

        room = abacus_mp_manager.create_room(chat_id, user.id, user.first_name, user.username)
        if not room:
            await bot.send_message(chat_id=chat_id, text="❌ Could not create the room. Please try again.")
            return

    safe_host = html.escape(user.first_name or "Player")
    lobby_msg = await bot.send_message(
        chat_id=chat_id,
        text=(
            f"👑 <b>BATTLE ROYALE ROOM LOBBY</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👑 <b>Host:</b> {safe_host}\n"
            f"🎯 <b>Mode:</b> Elimination (Last Player Standing)\n\n"
            f"👥 <b>Players Joined (1):</b>\n"
            f"1. {safe_host}\n\n"
            f"Tap <b>Join Room</b> below to enter!"
        ),
        parse_mode="HTML",
        reply_markup=get_room_lobby_kb(chat_id),
    )
    room.lobby_message_id = lobby_msg.message_id


@abacus_mp_router.message(Command("room"))
async def cmd_create_room(message: Message) -> None:
    if not message.from_user:
        return
    if await guard_maintenance(message):
        return
    await create_room_flow(message.bot, message.chat.id, str(message.chat.type), message.from_user)


@abacus_mp_router.callback_query(F.data.startswith("mp_"))
async def handle_room_callback(callback: CallbackQuery) -> None:
    if not callback.message or not callback.from_user:
        return
    data = callback.data or ""
    user = callback.from_user

    if data == "mp_rehost":
        if await guard_maintenance(callback):
            return
        await safe_callback_answer(callback)
        await create_room_flow(
            callback.bot,
            callback.message.chat.id,
            str(callback.message.chat.type),
            user,
        )
        return

    parts = data.split("_")
    action = parts[1]
    room_chat_id = int(parts[2])

    if action in ("join", "start") and await guard_maintenance(callback):
        return

    room = abacus_mp_manager.get_room(room_chat_id)
    if not room:
        await safe_callback_answer(callback, "This room no longer exists or has already closed.", show_alert=True)
        return

    if action == "join":
        if room.is_started:
            await safe_callback_answer(callback, "The match has already started!", show_alert=True)
            return
        if user.id in abacus_mp_manager.user_to_room:
            await safe_callback_answer(callback, "You are already in this or another active room!", show_alert=True)
            return

        room.add_player(user.id, user.username, user.first_name)
        abacus_mp_manager.user_to_room[user.id] = room_chat_id
        await safe_callback_answer(callback, "Joined the lobby! 🎉")

        player_list = "\n".join([f"{i+1}. {_player_name_html(p)}" for i, p in enumerate(room.players.values())])
        await safe_edit_text(
            callback.message,
            f"👑 <b>BATTLE ROYALE ROOM LOBBY</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👑 <b>Host:</b> {_player_name_html(room.players[room.host_id])}\n"
            f"🎯 <b>Mode:</b> Elimination (Last Player Standing)\n\n"
            f"👥 <b>Players Joined ({len(room.players)}):</b>\n"
            f"{player_list}\n\n"
            f"Waiting for the host to start the match...",
            parse_mode="HTML",
            reply_markup=get_room_lobby_kb(room_chat_id),
        )

    elif action == "leave":
        if room.is_started:
            await safe_callback_answer(callback, "The match is already running! Use /leaveroom to forfeit.", show_alert=True)
            return
        if user.id not in room.players:
            await safe_callback_answer(callback, "You are not in this room.", show_alert=True)
            return
        if user.id == room.host_id:
            await safe_callback_answer(callback, "The host cannot leave; tap Cancel Room to close the lobby.", show_alert=True)
            return

        room.remove_player(user.id)
        abacus_mp_manager.user_to_room.pop(user.id, None)
        await safe_callback_answer(callback, "You left the room.")

        player_list = "\n".join([f"{i+1}. {_player_name_html(p)}" for i, p in enumerate(room.players.values())])
        await safe_edit_text(
            callback.message,
            f"👑 <b>BATTLE ROYALE ROOM LOBBY</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👑 <b>Host:</b> {_player_name_html(room.players[room.host_id])}\n"
            f"🎯 <b>Mode:</b> Elimination (Last Player Standing)\n\n"
            f"👥 <b>Players Joined ({len(room.players)}):</b>\n"
            f"{player_list}\n",
            parse_mode="HTML",
            reply_markup=get_room_lobby_kb(room_chat_id),
        )

    elif action == "start":
        if user.id != room.host_id:
            await safe_callback_answer(callback, "Only the room host can start the match!", show_alert=True)
            return
        if len(room.players) < ABACUS_MP_MIN_PLAYERS:
            await safe_callback_answer(
                callback,
                f"At least {ABACUS_MP_MIN_PLAYERS} players are required to start the match!",
                show_alert=True,
            )
            return

        await safe_callback_answer(callback, "Starting match!")
        await safe_edit_reply_markup(callback.message, reply_markup=None)
        await start_multiplayer_match(room_chat_id, callback.bot)

    elif action == "cancel":
        if user.id != room.host_id and not await is_admin_or_owner(user.id):
            await safe_callback_answer(callback, "Only the host or an admin can cancel this room!", show_alert=True)
            return
        _mp_match_stats.pop(room_chat_id, None)
        abacus_mp_manager.cleanup_room(room_chat_id)
        await safe_callback_answer(callback, "Room cancelled.")
        await safe_edit_text(
            callback.message,
            "🛑 <b>Room Cancelled!</b>",
            parse_mode="HTML",
            reply_markup=get_mp_restart_kb(),
        )


async def start_multiplayer_match(chat_id: int, bot: Bot) -> None:
    room = abacus_mp_manager.get_room(chat_id)
    if not room:
        return
    room.is_started = True
    room.initial_player_count = len(room.players)
    room.current_level = 1
    room.is_sudden_death = False
    _mp_match_stats[chat_id] = {
        p.user_id: {"rounds_survived": 0, "fastest_solve": None, "xp_earned": 0}
        for p in room.players.values()
    }

    players_info = [(p.user_id, _player_db_name(p)) for p in room.players.values()]
    asyncio.create_task(_bg_record_mp_played(players_info))

    await bot.send_message(
        chat_id=chat_id,
        text=(
            "🚀 <b>BATTLE ROYALE STARTED!</b>\n\n"
            "• Each player gets a unique question (same level).\n"
            "• Answering correctly awards <b>Instant XP</b> and keeps you alive.\n"
            "• Wrong answers are allowed—keep trying until time runs out.\n"
            "• Run out of time and you are <b>ELIMINATED</b>!\n\n"
            "Starting Round 1..."
        ),
        parse_mode="HTML",
    )
    await init_level_round(chat_id, bot)


async def init_level_round(chat_id: int, bot: Bot) -> None:
    room = abacus_mp_manager.get_room(chat_id)
    if not room:
        return

    async with room.lock:
        room.round_start_active_ids = [p.user_id for p in room.alive_players]
        room.current_turn_index = 0

    label = f"⚡ Sudden Death ({room.sudden_death_round})" if room.is_sudden_death else f"Level Q{room.current_level}"
    active_names = ", ".join([_player_name_html(room.players[uid]) for uid in room.round_start_active_ids])

    await bot.send_message(
        chat_id=chat_id,
        text=(
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🏁 <b>ROUND START: {html.escape(label)}</b>\n"
            f"Surviving Players: {active_names}\n"
            f"━━━━━━━━━━━━━━━━━━━━"
        ),
        parse_mode="HTML",
    )
    await run_next_player_turn(chat_id, bot)


async def run_next_player_turn(chat_id: int, bot: Bot) -> None:
    room = abacus_mp_manager.get_room(chat_id)
    if not room:
        return

    current_uid: int | None = None
    q_text = ""
    ans = 0
    time_limit = 0
    player_tag_html = ""
    current_level = 1
    difficulty_name = ""

    async with room.lock:
        if abacus_mp_manager.get_room(chat_id) is not room or not room.is_started:
            return
        while room.current_turn_index < len(room.round_start_active_ids):
            cand_uid = room.round_start_active_ids[room.current_turn_index]
            cand_player = room.players.get(cand_uid)
            if cand_player and cand_player.is_alive:
                current_uid = cand_uid
                player_tag_html = _player_tag_html(cand_player)
                break
            room.current_turn_index += 1

        if current_uid is None:
            asyncio.create_task(evaluate_level_completion(chat_id, bot))
            return

        current_level = room.current_level
        effective_level = min(ABACUS_CLASSIC_MAX_ROUND, current_level)
        spec = ABACUS_LEVEL_SPECS.get(effective_level, ABACUS_LEVEL_SPECS[ABACUS_CLASSIC_MAX_ROUND])
        q_text, ans = generate_question(effective_level)
        time_limit = spec.time_limit
        difficulty_name = spec.difficulty_name

    try:
        msg = await bot.send_message(
            chat_id=chat_id,
            text=(
                f"👤 <b>TURN:</b> {player_tag_html}\n"
                f"🎯 Level Q{current_level} ({html.escape(difficulty_name)})\n\n"
                f"{html.escape(q_text)}\n\n"
                f"⏱️ <code>{time_limit} seconds</code>"
            ),
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Failed sending Battle Royale turn message in chat %s for user %s", chat_id, current_uid)
        async with room.lock:
            if abacus_mp_manager.get_room(chat_id) is room and room.is_started:
                room.current_turn_index += 1
        asyncio.create_task(run_next_player_turn(chat_id, bot))
        return

    async with room.lock:
        if abacus_mp_manager.get_room(chat_id) is not room or not room.is_started:
            return
        player = room.players.get(current_uid)
        if not player or not player.is_alive:
            room.current_turn_index += 1
            asyncio.create_task(run_next_player_turn(chat_id, bot))
            return

        turn = RoomTurn(
            player_id=current_uid,
            question=q_text,
            correct_answer=int(ans),
            message_id=msg.message_id,
            start_time=time.time(),
        )
        room.current_turn = turn

        async def _on_timeout(cid: int, pid: int, lvl: int) -> None:
            await handle_mp_turn_timeout(cid, pid, lvl, bot)

        turn.timer_task = asyncio.create_task(
            abacus_mp_manager.start_turn_timer(
                chat_id, current_uid, current_level, time_limit, _on_timeout
            )
        )


async def handle_mp_turn_timeout(chat_id: int, player_id: int, level: int, bot: Bot) -> None:
    room = abacus_mp_manager.get_room(chat_id)
    if not room:
        return

    player_name = ""
    correct_ans = 0

    async with room.lock:
        turn = room.current_turn
        if not turn or turn.player_id != player_id or turn.is_resolved:
            return
        turn.is_resolved = True
        correct_ans = turn.correct_answer

        player = room.players.get(player_id)
        if player:
            player.is_alive = False
            player_name = _player_name_html(player)

        room.current_turn_index += 1

    try:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                f"⏰ <b>TIME'S UP!</b>\n"
                f"❌ <b>{player_name}</b> failed to answer in time and was <b>ELIMINATED</b>!\n"
                f"✅ Correct Answer: <code>{correct_ans}</code>"
            ),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.error(f"Error sending mp timeout: {e}")

    await run_next_player_turn(chat_id, bot)


@abacus_mp_router.message(F.text & ~F.text.startswith("/"), _ActiveMPRoomFilter())
async def handle_mp_message_answer(message: Message) -> None:
    if not message.from_user or not message.text:
        return
    chat_id = message.chat.id
    user_id = message.from_user.id
    room = abacus_mp_manager.get_room(chat_id)
    if not room or not room.is_started:
        return

    clean_text = message.text.strip().replace("−", "-").replace("—", "-").replace("–", "-")
    try:
        val = int(clean_text)
    except ValueError:
        return

    time_taken = 0.0
    player = None

    async with room.lock:
        turn = room.current_turn
        if not turn or turn.is_resolved or turn.player_id != user_id:
            return

        if val != turn.correct_answer:
            return

        turn.is_resolved = True
        if turn.timer_task:
            turn.timer_task.cancel()

        time_taken = max(0.1, round(time.time() - turn.start_time, 2))
        player = room.players.get(user_id)
        if player:
            player.current_round_time = time_taken

        room.current_turn_index += 1

    if not player:
        return

    effective_lvl = min(ABACUS_CLASSIC_MAX_ROUND, room.current_level)
    spec = ABACUS_LEVEL_SPECS.get(effective_lvl, ABACUS_LEVEL_SPECS[ABACUS_CLASSIC_MAX_ROUND])
    earned_xp = spec.base_xp

    p_stats = _mp_match_stats.setdefault(chat_id, {}).setdefault(
        user_id, {"rounds_survived": 0, "fastest_solve": None, "xp_earned": 0}
    )
    p_stats["rounds_survived"] = int(p_stats.get("rounds_survived", 0)) + 1
    prev_best = p_stats.get("fastest_solve")
    p_stats["fastest_solve"] = time_taken if prev_best is None else min(float(prev_best), time_taken)
    p_stats["xp_earned"] = int(p_stats.get("xp_earned", 0)) + earned_xp

    asyncio.create_task(_bg_record_mp_answer(user_id, _player_db_name(player), earned_xp))

    await message.reply(
        f"✅ <b>CORRECT!</b> {_player_name_html(player)} solved it in <code>{time_taken}s</code>!\n"
        f"🎉 Survived &amp; earned <b>+{earned_xp} XP</b>!",
        parse_mode="HTML",
    )

    await run_next_player_turn(chat_id, message.bot)


async def evaluate_level_completion(chat_id: int, bot: Bot) -> None:
    room = abacus_mp_manager.get_room(chat_id)
    if not room:
        return

    async with room.lock:
        if abacus_mp_manager.get_room(chat_id) is not room:
            return
        survivors = room.alive_players
        completed_level = room.current_level

        for p in survivors:
            p.cumulative_time += p.current_round_time
            p.current_round_time = 0.0

        # Case 1: Everyone eliminated in Round 1
        if len(survivors) == 0 and completed_level == 1 and not room.is_sudden_death:
            _mp_match_stats.pop(chat_id, None)
            abacus_mp_manager.cleanup_room(chat_id)
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    f"💥 <b>BATTLE ROYALE — MATCH OVER!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💀 All {room.initial_player_count} contenders fell in <b>Round Q1</b>!\n"
                    f"🥇 <b>Champion:</b> None\n"
                    f"🛡️ <b>Rounds Survived:</b> <code>0</code>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💡 Rehost the arena anytime with <code>/room</code>!"
                ),
                parse_mode="HTML",
                reply_markup=get_mp_restart_kb(),
            )
            return

        # Case 2: Everyone eliminated in Round N (Tiebreaker)
        if len(survivors) == 0:
            stats_map = _mp_match_stats.pop(chat_id, {})
            candidates = [room.players[uid] for uid in room.round_start_active_ids]
            sorted_candidates = sorted(candidates, key=lambda x: x.cumulative_time)
            min_time = sorted_candidates[0].cumulative_time
            winners = [p for p in sorted_candidates if abs(p.cumulative_time - min_time) < 0.001]
            rounds_survived = max(0, completed_level - 1)
            fastest_summary = _get_fastest_solve_summary(room, stats_map)

            non_winners = [p for p in sorted_candidates if p not in winners]
            if not non_winners:
                winner_ids = {w.user_id for w in winners}
                others = [p for p in room.players.values() if p.user_id not in winner_ids]
                others.sort(
                    key=lambda p: (int(stats_map.get(p.user_id, {}).get("rounds_survived", 0)), -p.cumulative_time),
                    reverse=True,
                )
                runner_up = others[0] if others else None
            else:
                runner_up = non_winners[0]

            runner_up_line = (
                f"🥈 <b>Runner-Up:</b> {_player_tag_html(runner_up)} (<code>{runner_up.cumulative_time:.2f}s</code>)\n"
                if runner_up
                else ""
            )

            score_lines = "\n".join([
                f"• {_player_name_html(p)}: <code>{p.cumulative_time:.2f}s</code>"
                for p in sorted_candidates
            ])

            if len(winners) == 1:
                w = winners[0]
                bonus_xp = room.initial_player_count * completed_level * ABACUS_MP_TIE_BONUS_MULT
                w_round_xp = int(stats_map.get(w.user_id, {}).get("xp_earned", 0))
                xp_detail = f" (<code>+{w_round_xp} XP</code> in rounds)" if w_round_xp > 0 else ""
                asyncio.create_task(_bg_record_mp_winner([(w.user_id, _player_db_name(w))], bonus_xp))

                text = (
                    f"🏆 <b>ABACUS BATTLE ROYALE PODIUM</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💥 Everyone fell in <b>Q{completed_level}</b> — fastest total time wins!\n\n"
                    f"🥇 <b>Champion:</b> {_player_tag_html(w)} (<code>{w.cumulative_time:.2f}s</code>)\n"
                    f"{runner_up_line}"
                    f"🛡️ <b>Rounds Survived:</b> <code>{rounds_survived}</code>\n"
                    f"⚡ <b>Fastest Solve:</b> {fastest_summary}\n"
                    f"🎁 <b>XP Bonuses:</b> <b>+{bonus_xp} XP</b> Tiebreaker Bonus{xp_detail}\n\n"
                    f"⏱️ <b>Finalist Times:</b>\n"
                    f"{score_lines}\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💡 Rehost the arena anytime with <code>/room</code>!"
                )
            else:
                joint_names = " &amp; ".join([f"<b>{_player_name_html(w)}</b>" for w in winners])
                bonus_xp = (room.initial_player_count * completed_level * ABACUS_MP_TIE_BONUS_MULT) // len(winners)
                asyncio.create_task(
                    _bg_record_mp_winner([(w.user_id, _player_db_name(w)) for w in winners], bonus_xp)
                )

                text = (
                    f"🏆 <b>ABACUS BATTLE ROYALE PODIUM (TIE)</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💥 Everyone fell in <b>Q{completed_level}</b> — dead heat tiebreaker!\n\n"
                    f"🥇 <b>Joint Champions:</b> {joint_names} (<code>{min_time:.2f}s</code>)\n"
                    f"{runner_up_line}"
                    f"🛡️ <b>Rounds Survived:</b> <code>{rounds_survived}</code>\n"
                    f"⚡ <b>Fastest Solve:</b> {fastest_summary}\n"
                    f"🎁 <b>XP Bonuses:</b> <b>+{bonus_xp} XP each</b>\n\n"
                    f"⏱️ <b>Finalist Times:</b>\n"
                    f"{score_lines}\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💡 Rehost the arena anytime with <code>/room</code>!"
                )

            abacus_mp_manager.cleanup_room(chat_id)
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode="HTML",
                reply_markup=get_mp_restart_kb(),
            )
            return

        # Case 3: Last Player Standing (Champion)
        if len(survivors) == 1:
            stats_map = _mp_match_stats.pop(chat_id, {})
            winner = survivors[0]
            bonus_xp = room.initial_player_count * completed_level * ABACUS_MP_CHAMPS_BONUS_MULT
            asyncio.create_task(_bg_record_mp_winner([(winner.user_id, _player_db_name(winner))], bonus_xp))

            others = [p for p in room.players.values() if p.user_id != winner.user_id]
            others.sort(
                key=lambda p: (int(stats_map.get(p.user_id, {}).get("rounds_survived", 0)), -p.cumulative_time),
                reverse=True,
            )
            runner_up = others[0] if others else None
            if runner_up:
                ru_rounds = int(stats_map.get(runner_up.user_id, {}).get("rounds_survived", 0))
                runner_up_line = f"🥈 <b>Runner-Up:</b> {_player_tag_html(runner_up)} (<code>{ru_rounds}</code> rounds)\n"
            else:
                runner_up_line = ""

            fastest_summary = _get_fastest_solve_summary(room, stats_map)
            w_round_xp = int(stats_map.get(winner.user_id, {}).get("xp_earned", 0))
            xp_detail = f" (<code>+{w_round_xp} XP</code> in rounds)" if w_round_xp > 0 else ""

            text = (
                f"🏆 <b>ABACUS BATTLE ROYALE PODIUM</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🥇 <b>Champion:</b> {_player_tag_html(winner)}\n"
                f"{runner_up_line}"
                f"🛡️ <b>Rounds Survived:</b> <code>{completed_level}</code> (Cleared Q{completed_level})\n"
                f"⚡ <b>Fastest Solve:</b> {fastest_summary}\n"
                f"⏱️ <b>Total Speed Time:</b> <code>{winner.cumulative_time:.2f}s</code>\n"
                f"🎁 <b>XP Bonuses:</b> <b>+{bonus_xp} XP</b> Champion Bonus{xp_detail}\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"👑 Last player standing! Rehost anytime with <code>/room</code>!"
            )
            abacus_mp_manager.cleanup_room(chat_id)
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode="HTML",
                reply_markup=get_mp_restart_kb(),
            )
            return

        # Advance to next level or Sudden Death after Q30
        if room.current_level >= ABACUS_CLASSIC_MAX_ROUND:
            room.is_sudden_death = True
            room.sudden_death_round += 1
        else:
            room.current_level += 1

    await init_level_round(chat_id, bot)


@abacus_mp_router.message(Command("cancelroom"))
async def cmd_cancelroom(message: Message) -> None:
    if not message.from_user:
        return
    chat_id = message.chat.id
    user = message.from_user
    room = abacus_mp_manager.get_room(chat_id)
    if not room:
        await message.answer("There is no active room in this group.")
        return
    if user.id != room.host_id and not await is_admin_or_owner(user.id):
        await message.answer("Only the room host or a bot admin can cancel this match.")
        return

    lobby_msg_id = room.lobby_message_id if not room.is_started else None
    _mp_match_stats.pop(chat_id, None)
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
    await message.answer("🛑 Multiplayer room has been cancelled.", reply_markup=get_mp_restart_kb())


@abacus_mp_router.message(Command("leaveroom"))
async def cmd_leaveroom(message: Message) -> None:
    if not message.from_user:
        return
    user = message.from_user
    chat_id = message.chat.id
    room = abacus_mp_manager.get_room(chat_id)
    if not room or user.id not in room.players:
        await message.answer("You are not in any room in this group.")
        return

    if not room.is_started:
        if user.id == room.host_id:
            await message.answer("The host cannot leave the room. Use <code>/cancelroom</code> to cancel it.", parse_mode="HTML")
            return
        room.remove_player(user.id)
        abacus_mp_manager.user_to_room.pop(user.id, None)
        await message.answer(f"👋 {html.escape(user.first_name or 'Player')} left the lobby.", parse_mode="HTML")
    else:
        async with room.lock:
            p = room.players[user.id]
            p.is_alive = False
            if room.current_turn and room.current_turn.player_id == user.id:
                if room.current_turn.timer_task:
                    room.current_turn.timer_task.cancel()
                room.current_turn.is_resolved = True
                room.current_turn_index += 1
                asyncio.create_task(run_next_player_turn(chat_id, message.bot))

        await message.answer(f"🛑 {html.escape(user.first_name or 'Player')} surrendered and was eliminated!", parse_mode="HTML")
