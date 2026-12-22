"""
handlers/abacus/solo_router.py
------------------------------
Isolated aiogram Router for Abacus Solo Classic (Q1–Q30) and /game mode selector.
"""

import asyncio
import html
import logging
import time
from typing import Dict, Optional
from aiogram import Router, F, Bot
from aiogram.enums import ChatType
from aiogram.filters import Command, BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from game_settings import ABACUS_LEVEL_SPECS, ABACUS_CLASSIC_MAX_ROUND
from database.abacus_repo import increment_abacus_full_clear, record_correct_answer
from database.common_repo import record_game_streak
from handlers.abacus.math_engine import generate_question
from handlers.abacus.player_system import calculate_abacus_level, get_abacus_badge
from handlers.abacus.game_manager import abacus_game_manager, ActiveRound
from handlers.abacus.mp_router import create_room_flow
from keyboards.abacus_kb import get_abacus_restart_kb
from middlewares.access import guard_maintenance
from states.game_states import AbacusStates
from utils.chat_lock import (
    check_chat_game_available,
    format_chat_busy_message,
    get_chat_start_lock,
)
from utils.telegram_helpers import (
    react_winner,
    safe_answer,
    safe_callback_answer,
    safe_edit_text,
    safe_edit_reply_markup,
    safe_reply,
)
from utils.ttl_cache import invalidate_abacus_caches
from utils.ui_theme import (
    format_abacus_question,
    format_abacus_solo_win,
    format_abacus_summit_poster,
    format_abacus_timeout,
    format_error,
    format_game_feedback,
    format_notice,
)

logger = logging.getLogger(__name__)
abacus_solo_router = Router(name="abacus_solo")

# In-memory cache of (total_xp, correct_answers) so solo replies never block on DB writes.
_solo_player_cache: Dict[int, Dict[str, int]] = {}
# Per-round start timestamps keyed by round_id for individual solve speed calculation.
_round_start_times: Dict[int, float] = {}


def _format_solved_equation(q_expr: str, correct_ans: int) -> str:
    clean_expr = q_expr.strip()
    if clean_expr.startswith("Find ?:"):
        body = clean_expr[len("Find ?:") :].strip()
        return f"{body.replace('?', str(correct_ans))} (? = {correct_ans})"
    if clean_expr.endswith("= ?"):
        clean_expr = clean_expr[:-3].rstrip()
    elif clean_expr.endswith("=?"):
        clean_expr = clean_expr[:-2].rstrip()
    return f"{clean_expr} = {correct_ans}"


async def _bg_record_solo_answer(
    bot: Bot,
    chat_id: int,
    user_id: int,
    username_val: str,
    username_display: str,
    xp_gain: int,
    was_cached: bool,
) -> None:
    try:
        updated_player = await record_correct_answer(user_id, username_val, xp_gain)
        await record_game_streak(user_id, "abacus")
        invalidate_abacus_caches(user_id)
        new_xp = int(updated_player["total_xp"])
        new_correct = int(updated_player["correct_answers"])

        cached = _solo_player_cache.get(user_id)
        if cached is None or new_xp >= cached["total_xp"]:
            _solo_player_cache[user_id] = {
                "total_xp": new_xp,
                "correct_answers": new_correct,
            }

        if not was_cached:
            old_level = calculate_abacus_level(max(0, new_xp - xp_gain))
            new_level = calculate_abacus_level(new_xp)
            if new_level > old_level:
                badge = get_abacus_badge(new_level)
                await bot.send_message(
                    chat_id=chat_id,
                    text=(
                        f"🎉 <b>ABACUS LEVEL UP!</b>\n"
                        f"{html.escape(username_display)} reached <b>Level {new_level}</b> ({html.escape(badge)})!"
                    ),
                    parse_mode="HTML",
                )
    except Exception:
        logger.exception("Background record_correct_answer failed for user %s", user_id)


def _parse_int_answer(text: str | None) -> int | None:
    if not text:
        return None
    clean = text.strip().replace("−", "-").replace("—", "-").replace("–", "-")
    try:
        return int(clean)
    except ValueError:
        return None


class _ActiveSoloRoundFilter(BaseFilter):
    """Matches only when the chat has an unresolved Solo Classic round and text is an integer."""

    async def __call__(self, message: Message) -> bool:
        session = abacus_game_manager.sessions.get(message.chat.id)
        if not session or not session.active_round or session.active_round.is_resolved:
            return False
        return _parse_int_answer(message.text) is not None


async def start_new_round(chat_id: int, bot: Bot) -> None:
    session = abacus_game_manager.sessions.get(chat_id)
    if not session or not session.in_progress:
        return

    async with session.lock:
        if not session.in_progress or chat_id not in abacus_game_manager.sessions:
            return
        level = session.current_level
        spec = ABACUS_LEVEL_SPECS.get(level, ABACUS_LEVEL_SPECS[ABACUS_CLASSIC_MAX_ROUND])
        question_text, answer = generate_question(level)

    msg = await bot.send_message(
        chat_id=chat_id,
        text=format_abacus_question(
            level=level,
            difficulty_name=spec.difficulty_name,
            question_text=question_text,
            time_limit=spec.time_limit,
            xp_reward=spec.base_xp,
        ),
        parse_mode="HTML",
    )

    async with session.lock:
        if not session.in_progress or abacus_game_manager.sessions.get(chat_id) is not session:
            return
        round_id = msg.message_id
        active = ActiveRound(
            round_id=round_id,
            question_level=level,
            question=question_text,
            correct_answer=int(answer),
            message_id=msg.message_id,
        )
        session.active_round = active
        _round_start_times[round_id] = time.time()

        async def _on_timeout(cid: int, rid: int) -> None:
            await handle_round_timeout(cid, rid, bot)

        active.task = asyncio.create_task(
            abacus_game_manager.start_timer(chat_id, round_id, spec.time_limit, _on_timeout)
        )


async def handle_round_timeout(chat_id: int, round_id: int, bot: Bot) -> None:
    session = abacus_game_manager.sessions.get(chat_id)
    if not session:
        return
    correct_ans = None
    q_expr = ""
    q_level = 1

    async with session.lock:
        active = session.active_round
        if not active or active.round_id != round_id or active.is_resolved:
            return
        active.is_resolved = True
        correct_ans = active.correct_answer
        q_expr = active.question
        q_level = active.question_level
        _round_start_times.pop(round_id, None)

    solved_eq = _format_solved_equation(q_expr, int(correct_ans))

    try:
        await bot.send_message(
            chat_id=chat_id,
            text=format_abacus_timeout(q_level, solved_eq),
            parse_mode="HTML",
            reply_markup=get_abacus_restart_kb(),
        )
    except Exception as e:
        logger.error(f"Error sending timeout: {e}")

    await abacus_game_manager.end_session(chat_id)


@abacus_solo_router.message(Command("game"))
async def cmd_game(message: Message, state: FSMContext) -> None:
    if await guard_maintenance(message):
        return
    if message.chat.type == ChatType.PRIVATE:
        await safe_answer(
            message,
            format_error("GROUP ONLY", "Abacus <code>/game</code> must be run inside a group!"),
        )
        return

    chat_id = message.chat.id
    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await safe_answer(message, format_chat_busy_message(active_game))
            return

        session = abacus_game_manager.get_session(chat_id)
        async with session.lock:
            session.current_level = 1
            session.starter_id = message.from_user.id if message.from_user else None
            session.is_clean_full_run = True
            session.in_progress = True

        await state.set_state(AbacusStates.playing_classic)
        await start_new_round(chat_id, message.bot)


@abacus_solo_router.callback_query(F.data.startswith("mode_"))
async def on_mode_select_callback(callback: CallbackQuery, state: FSMContext) -> None:
    if await guard_maintenance(callback):
        return
    await safe_callback_answer(callback)
    if not callback.message or not callback.from_user:
        return
    data = callback.data

    if data == "mode_classic":
        if callback.message.chat.type == ChatType.PRIVATE:
            await safe_edit_text(
                callback.message,
                "🧮 Abacus <code>/game</code> must be run inside a group!",
                reply_markup=None,
                parse_mode="HTML",
            )
            return

        chat_id = callback.message.chat.id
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

            session = abacus_game_manager.get_session(chat_id)
            async with session.lock:
                session.current_level = 1
                session.starter_id = callback.from_user.id
                session.is_clean_full_run = True
                session.in_progress = True

            await state.set_state(AbacusStates.playing_classic)
            await safe_edit_text(callback.message, "⚡ Starting Abacus Classic Game...", parse_mode=None)
            await start_new_round(chat_id, callback.bot)

    elif data == "mode_room":
        await state.set_state(AbacusStates.in_room)
        try:
            await callback.message.delete()
        except Exception:
            pass
        await create_room_flow(
            callback.bot,
            callback.message.chat.id,
            str(callback.message.chat.type),
            callback.from_user,
        )


@abacus_solo_router.callback_query(F.data == "start_game")
async def on_restart_callback(callback: CallbackQuery, state: FSMContext) -> None:
    if await guard_maintenance(callback):
        return
    await safe_callback_answer(callback)
    if not callback.message or not callback.from_user:
        return
    if callback.message.chat.type == ChatType.PRIVATE:
        return

    chat_id = callback.message.chat.id
    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await callback.message.answer(format_chat_busy_message(active_game), parse_mode="HTML")
            return

        session = abacus_game_manager.get_session(chat_id)
        async with session.lock:
            session.current_level = 1
            session.starter_id = callback.from_user.id
            session.is_clean_full_run = True
            session.in_progress = True

        await state.set_state(AbacusStates.playing_classic)
        await safe_edit_reply_markup(callback.message, reply_markup=None)
        await start_new_round(chat_id, callback.bot)


@abacus_solo_router.callback_query(F.data == "abacus_room")
async def on_open_room_callback(callback: CallbackQuery, state: FSMContext) -> None:
    if await guard_maintenance(callback):
        return
    await safe_callback_answer(callback)
    if not callback.message or not callback.from_user:
        return
    await safe_edit_reply_markup(callback.message, reply_markup=None)
    await state.set_state(AbacusStates.in_room)
    await create_room_flow(
        callback.bot,
        callback.message.chat.id,
        str(callback.message.chat.type),
        callback.from_user,
    )


@abacus_solo_router.message(Command("cancelabacus"))
async def cmd_cancel_abacus(message: Message, state: FSMContext) -> None:
    chat_id = message.chat.id
    if not abacus_game_manager.has_active_round(chat_id):
        await safe_answer(
            message,
            format_notice("NO ACTIVE GAME", "There is no active Abacus Classic game to cancel.", icon="ℹ️"),
        )
        return

    session = abacus_game_manager.sessions.get(chat_id)
    if session and session.active_round:
        _round_start_times.pop(session.active_round.round_id, None)
    await abacus_game_manager.end_session(chat_id)
    await state.clear()
    await safe_answer(
        message,
        format_game_feedback("🛑", "GAME CANCELLED", "Abacus game cancelled."),
        reply_markup=get_abacus_restart_kb(),
    )


@abacus_solo_router.message(F.text & ~F.text.startswith("/"), _ActiveSoloRoundFilter())
async def handle_solo_answer(message: Message) -> None:
    chat = message.chat
    user = message.from_user
    if not user or not message.text:
        return

    clean_text = (
        message.text.strip()
        .replace("−", "-")
        .replace("—", "-")
        .replace("–", "-")
    )

    try:
        user_answer = int(clean_text)
    except ValueError:
        return

    session = abacus_game_manager.sessions.get(chat.id)
    if not session or not session.active_round or session.active_round.is_resolved:
        return

    is_session_complete = False
    xp_gain = 0
    q_expr = ""
    correct_ans = 0
    q_level = 1
    round_start = 0.0
    username_val = user.username or None
    username_display = f"@{user.username}" if user.username else user.first_name

    async with session.lock:
        active = session.active_round
        if not active or active.is_resolved:
            return

        if user_answer != int(active.correct_answer):
            return

        active.is_resolved = True
        if active.task:
            active.task.cancel()

        q_expr = active.question
        correct_ans = int(active.correct_answer)
        q_level = active.question_level
        round_start = _round_start_times.pop(active.round_id, 0.0)
        level_spec = ABACUS_LEVEL_SPECS.get(
            q_level, ABACUS_LEVEL_SPECS[ABACUS_CLASSIC_MAX_ROUND]
        )
        xp_gain = level_spec.base_xp
        is_session_complete = session.current_level >= ABACUS_CLASSIC_MAX_ROUND
        is_clean_clear = is_session_complete and getattr(session, "is_clean_full_run", False)
        if not is_session_complete:
            session.current_level += 1

    solve_speed = max(0.1, round(time.time() - round_start, 2)) if round_start > 0 else 0.0
    solved_eq = _format_solved_equation(q_expr, correct_ans)

    cached = _solo_player_cache.get(user.id)
    was_cached = cached is not None
    level_up_badge: Optional[str] = None
    new_level = 1

    if cached is not None:
        old_level = calculate_abacus_level(cached["total_xp"])
        cached["total_xp"] += xp_gain
        cached["correct_answers"] += 1
        if is_clean_clear:
            cached["full_clears"] = int(cached.get("full_clears", 0)) + 1
        new_level = calculate_abacus_level(cached["total_xp"])
        if new_level > old_level:
            level_up_badge = get_abacus_badge(new_level)
        total_correct_val: Optional[int] = int(cached["correct_answers"])
    else:
        total_correct_val = None

    safe_display = html.escape(username_display)
    speed_str = f"{solve_speed:.2f}s" if solve_speed > 0 else "⚡"

    asyncio.create_task(react_winner(message.bot, chat.id, message.message_id))

    if is_session_complete and is_clean_clear:
        try:
            new_clears = await increment_abacus_full_clear(user.id, username_val)
            if cached is not None:
                cached["full_clears"] = new_clears
        except Exception:
            logger.exception("Failed incrementing full_clears for user %s", user.id)
            new_clears = int(cached.get("full_clears", 1)) if cached is not None else 1
        poster_text = format_abacus_summit_poster(
            solver_display=safe_display,
            solved_eq=solved_eq,
            speed_str=speed_str,
            xp_gain=xp_gain,
            full_clears=new_clears,
            total_correct=total_correct_val,
        )
        await message.reply(poster_text, parse_mode="HTML", reply_markup=get_abacus_restart_kb())
    else:
        win_text = format_abacus_solo_win(
            is_complete=is_session_complete,
            max_round=ABACUS_CLASSIC_MAX_ROUND,
            q_level=q_level,
            solver_display=safe_display,
            solved_eq=solved_eq,
            speed_str=speed_str,
            xp_gain=xp_gain,
            total_correct=total_correct_val,
        )
        if is_session_complete:
            await message.reply(win_text, parse_mode="HTML", reply_markup=get_abacus_restart_kb())
        else:
            await message.reply(win_text, parse_mode="HTML")

    if level_up_badge:
        await message.bot.send_message(
            chat_id=chat.id,
            text=(
                f"🎉 <b>ABACUS LEVEL UP!</b>\n"
                f"{safe_display} reached <b>Level {new_level}</b> ({html.escape(level_up_badge)})!"
            ),
            parse_mode="HTML",
        )

    asyncio.create_task(
        _bg_record_solo_answer(
            message.bot,
            chat.id,
            user.id,
            username_val,
            username_display,
            xp_gain,
            was_cached,
        )
    )

    if is_session_complete:
        await abacus_game_manager.end_session(chat.id)
        return

    await start_new_round(chat.id, message.bot)
