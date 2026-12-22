"""
handlers/wordyan/router.py
--------------------------
Isolated aiogram Router for Wordyan (word-guessing game).
Handles /st, /new4, /new5, /new6, /cancelword, length callbacks, and word guesses.
"""

import asyncio
import html
import logging
from typing import Optional
from aiogram import Router, F
from aiogram.enums import ChatType
from aiogram.filters import Command, BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from game_settings import (
    WORDYAN_MAX_GUESSES,
    WORDYAN_VALID_LENGTHS,
    calculate_wordyan_points,
)
from database.common_repo import is_admin_or_owner
from database.common_repo import record_game_streak
from database.wordyan_repo import (
    award_wordyan_clue_assist,
    get_wordyan_rank_stats,
    record_game_win,
    record_game_loss,
)
from handlers.wordyan.engine import (
    wordyan_engine,
    calculate_wordyan_rank,
    get_wordyan_rank_title,
)
from keyboards.wordyan_kb import get_wordyan_length_kb, get_wordyan_end_kb
from middlewares.access import guard_maintenance
from states.game_states import WordyanStates
from utils.chat_lock import (
    check_chat_game_available,
    format_chat_busy_message,
    get_chat_start_lock,
)
from utils.telegram_helpers import (
    react_winner,
    safe_answer,
    safe_callback_answer,
    safe_edit_reply_markup,
    safe_edit_text,
    safe_reply,
)
from utils.ttl_cache import invalidate_wordyan_caches
from utils.ui_theme import (
    esc,
    format_error,
    format_fast_feedback,
    format_game_feedback,
    format_notice,
    format_success,
    format_wordyan_board as _theme_format_wordyan_board,
    format_wordyan_loss,
    format_wordyan_start,
    format_wordyan_win,
)

logger = logging.getLogger(__name__)
wordyan_router = Router(name="wordyan")


async def _prefetch_player_stats(user_id: int) -> None:
    seq = wordyan_engine.get_stats_seq(user_id)
    try:
        stats = await get_wordyan_rank_stats(user_id)
        wordyan_engine.set_cached_stats(user_id, stats, expected_seq=seq)
    except Exception:
        logger.exception("Failed to prefetch Wordyan stats for user %s", user_id)


async def _bg_record_game_win(
    user_id: int,
    first_name: str,
    username: Optional[str],
    word: str,
    length: int,
    used: int,
    elapsed_seconds: float,
    chat_id: int,
) -> None:
    try:
        await record_game_win(
            user_id=user_id,
            first_name=first_name,
            username=username,
            word=word,
            length=length,
            used=used,
            max_guesses=WORDYAN_MAX_GUESSES,
            elapsed_seconds=elapsed_seconds,
            chat_id=chat_id,
        )
        if length in (4, 5, 6):
            await record_game_streak(user_id, "wordyan")
        invalidate_wordyan_caches(user_id)
    except Exception:
        logger.exception("Background record_game_win failed for user %s", user_id)


async def _bg_record_game_loss(
    user_id: int,
    first_name: str,
    username: Optional[str],
    length: int,
) -> None:
    try:
        await record_game_loss(user_id, first_name, username, length=length)
        invalidate_wordyan_caches(user_id)
    except Exception:
        logger.exception("Background record_game_loss failed for user %s", user_id)


class _ActiveWordyanGuessFilter(BaseFilter):
    """
    Matches when there is an active Wordyan session for the sender (or shared group)
    and the message is a single alphabetic word (not a number for Abacus or multi-word chat).
    In groups, only words matching the active word length are matched so casual 1-word chat is ignored.
    """

    async def __call__(self, message: Message) -> bool:
        if not message.from_user or not message.text:
            return False
        session = wordyan_engine.get_active_session(message.chat.id, message.from_user.id)
        if not session:
            return False
        text = message.text.strip()
        if " " in text or not text.isalpha():
            return False
        if message.chat.id < 0 and len(text) != session.word_length:
            return False
        return True


def format_wordyan_board(
    guesses: list,
    length: int,
    used: int,
    include_footer: bool = True,
    mode_tag: Optional[str] = None,
    mode_rule: Optional[str] = None,
) -> str:
    return _theme_format_wordyan_board(
        guesses=guesses,
        length=length,
        used=used,
        max_guesses=WORDYAN_MAX_GUESSES,
        include_footer=include_footer,
        mode_tag=mode_tag,
        mode_rule=mode_rule,
    )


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


async def _start_wordyan_message(message: Message, length: int, state: FSMContext) -> None:
    if not message.from_user:
        return
    if await guard_maintenance(message):
        return
    chat_id = message.chat.id
    user_id = message.from_user.id

    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await safe_reply(message, format_chat_busy_message(active_game))
            return

        _, error = wordyan_engine.start_game(chat_id, user_id, length)
        if error:
            await safe_reply(message, format_notice("HOLD ON", esc(error)))
            return

    asyncio.create_task(_prefetch_player_stats(user_id))
    await state.set_state(WordyanStates.playing)
    await message.reply(
        format_wordyan_start(length, WORDYAN_MAX_GUESSES, chat_id < 0),
        parse_mode="HTML",
    )


@wordyan_router.message(Command("new4"))
async def cmd_new4(message: Message, state: FSMContext) -> None:
    await _start_wordyan_message(message, 4, state)


@wordyan_router.message(Command("new5"))
async def cmd_new5(message: Message, state: FSMContext) -> None:
    await _start_wordyan_message(message, 5, state)


@wordyan_router.message(Command("new6"))
async def cmd_new6(message: Message, state: FSMContext) -> None:
    await _start_wordyan_message(message, 6, state)


@wordyan_router.message(Command("st"))
async def cmd_st(message: Message, state: FSMContext) -> None:
    if await guard_maintenance(message):
        return
    chat_id = message.chat.id
    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await message.reply(format_chat_busy_message(active_game), parse_mode="HTML")
            return

    await state.set_state(WordyanStates.selecting_length)
    await message.reply(
        "🔤 <b>Select word length:</b>",
        reply_markup=get_wordyan_length_kb(),
        parse_mode="HTML",
    )


@wordyan_router.callback_query(F.data.startswith("len_"))
async def on_length_select(callback: CallbackQuery, state: FSMContext) -> None:
    if not callback.message or not callback.from_user:
        await safe_callback_answer(callback)
        return

    data = callback.data or ""
    if data == "len_cancel":
        await safe_callback_answer(callback)
        await state.clear()
        await safe_edit_text(callback.message, "Game cancelled.", parse_mode=None)
        return

    if await guard_maintenance(callback):
        return
    await safe_callback_answer(callback)

    length = int(data.split("_")[1])
    chat_id = callback.message.chat.id
    user_id = callback.from_user.id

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

        _, error = wordyan_engine.start_game(chat_id, user_id, length)
        if error:
            await safe_edit_text(callback.message, f"⚠️ {error}", parse_mode=None)
            return

    asyncio.create_task(_prefetch_player_stats(user_id))
    await state.set_state(WordyanStates.playing)
    await safe_edit_text(
        callback.message,
        format_wordyan_start(length, WORDYAN_MAX_GUESSES, chat_id < 0),
        parse_mode="HTML",
    )


@wordyan_router.callback_query(F.data.startswith("new_"))
async def on_wordyan_replay(callback: CallbackQuery, state: FSMContext) -> None:
    if not callback.message or not callback.from_user:
        await safe_callback_answer(callback)
        return
    try:
        length = int((callback.data or "").split("_", 1)[1])
    except (ValueError, IndexError):
        await safe_callback_answer(callback)
        return
    if length not in WORDYAN_VALID_LENGTHS:
        await safe_callback_answer(callback)
        return
    if await guard_maintenance(callback):
        return
    await safe_callback_answer(callback)

    chat_id = callback.message.chat.id
    user_id = callback.from_user.id

    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await safe_answer(callback.message, format_chat_busy_message(active_game))
            return

        _, error = wordyan_engine.start_game(chat_id, user_id, length)
        if error:
            await safe_answer(callback.message, format_notice("HOLD ON", esc(error)))
            return

    await safe_edit_reply_markup(callback.message, reply_markup=None)
    asyncio.create_task(_prefetch_player_stats(user_id))
    await state.set_state(WordyanStates.playing)
    await callback.message.answer(
        format_wordyan_start(length, WORDYAN_MAX_GUESSES, chat_id < 0),
        parse_mode="HTML",
    )


@wordyan_router.callback_query(F.data == "wordyan_st")
async def on_wordyan_change_length(callback: CallbackQuery, state: FSMContext) -> None:
    if not callback.message or not callback.from_user:
        await safe_callback_answer(callback)
        return
    if await guard_maintenance(callback):
        return
    await safe_callback_answer(callback)

    chat_id = callback.message.chat.id
    async with get_chat_start_lock(chat_id):
        available, active_game = check_chat_game_available(chat_id)
        if not available and active_game:
            await callback.message.answer(format_chat_busy_message(active_game), parse_mode="HTML")
            return

    await safe_edit_reply_markup(callback.message, reply_markup=None)
    await state.set_state(WordyanStates.selecting_length)
    await callback.message.answer(
        "🔤 <b>Select word length:</b>",
        reply_markup=get_wordyan_length_kb(),
        parse_mode="HTML",
    )


@wordyan_router.message(Command("cancelword"))
async def cmd_cancel_wordyan(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return
    chat_id = message.chat.id
    user_id = message.from_user.id

    if wordyan_engine.cancel_session(chat_id, user_id):
        await state.clear()
        await safe_reply(message, format_game_feedback("🛑", "GAME CANCELLED", "Active Wordyan game has been stopped."))
    elif wordyan_engine.has_active_chat_session(chat_id):
        if await _is_group_or_bot_admin(message, user_id):
            wordyan_engine.cancel_chat_sessions(chat_id)
            await state.clear()
            await safe_reply(message, format_game_feedback("🛑", "GAME CANCELLED", "Active Wordyan game has been stopped."))
        else:
            await safe_reply(
                message,
                format_error("ACCESS DENIED", "Only the game starter or an admin can cancel this game."),
            )
    else:
        await safe_reply(
            message,
            format_notice("NO ACTIVE GAME", "There is no active Wordyan game in this chat.", icon="ℹ️"),
        )


@wordyan_router.message(F.text & ~F.text.startswith("/"), _ActiveWordyanGuessFilter())
async def handle_wordyan_guesses(message: Message, state: FSMContext) -> None:
    """Processes alphabetic word guesses when there is an active Wordyan session."""
    chat_id = message.chat.id
    user = message.from_user
    if not user or not message.text:
        return

    session = wordyan_engine.get_active_session(chat_id, user.id)
    if not session:
        return

    text = message.text.strip()
    if len(text) != session.word_length:
        await safe_reply(
            message,
            format_fast_feedback("❌", text.upper(), f"wrong length (need {session.word_length}L)"),
        )
        return

    status, data = wordyan_engine.submit_guess(chat_id, user.id, text)

    if status == "IGNORE" or not data:
        return

    if status == "ALREADY_GUESSED":
        await safe_reply(
            message,
            format_fast_feedback("⚠️", data["word"], "already guessed"),
        )
        return

    if status == "INVALID_WORD":
        await safe_reply(
            message,
            format_fast_feedback("❌", data["word"], "not in dictionary"),
        )
        return

    if status == "CONTINUE":
        board_text = format_wordyan_board(data["guesses"], data["word_len"], data["used"], include_footer=True)
        await message.reply(board_text, parse_mode="HTML")

    elif status == "WIN":
        await state.clear()
        invalidate_wordyan_caches(user.id)
        elapsed = float(data.get("elapsed", 0.0))
        word_len = data["word_len"]
        points = calculate_wordyan_points(WORDYAN_MAX_GUESSES, data["used"], word_len)

        old_stats, new_stats = wordyan_engine.bump_cached_win(user.id, word_len, points)
        old_rank = calculate_wordyan_rank(
            old_stats["total"], old_stats[4], old_stats[5], old_stats[6]
        )
        new_rank = calculate_wordyan_rank(
            new_stats["total"], new_stats[4], new_stats[5], new_stats[6]
        )
        new_title = get_wordyan_rank_title(new_rank)

        clue_credits: Dict[int, int] = data.get("clue_credits") or {}
        clue_assists_display: list[tuple[str, int]] = []
        assist_awards: list[tuple[int, int]] = []
        for uid, credits in clue_credits.items():
            if uid == user.id or credits < 1:
                continue
            assist_xp = min(5, int(credits))
            assist_awards.append((uid, assist_xp))
            label = f"Player #{str(uid)[-4:]}"
            try:
                member = await message.chat.get_member(uid)
                if member and member.user:
                    label = member.user.first_name or (f"@{member.user.username}" if member.user.username else label)
            except Exception:
                pass
            clue_assists_display.append((label, assist_xp))

        winner_tag = f"@{html.escape(user.username)}" if user.username else html.escape(user.first_name or "Player")
        reply_text = format_wordyan_win(
            winner_tag=winner_tag,
            secret_word=data["secret"],
            used=data["used"],
            max_guesses=WORDYAN_MAX_GUESSES,
            elapsed=elapsed,
            points=points,
            rank_title=new_title,
            clue_assists=clue_assists_display,
        )
        await message.reply(
            reply_text,
            reply_markup=get_wordyan_end_kb(word_len),
            parse_mode="HTML",
        )
        asyncio.create_task(react_winner(message.bot, chat_id, message.message_id))

        if new_rank > old_rank:
            await message.reply(
                f"🎉 <b>WORDYAN RANK UP!</b>\n{winner_tag} promoted to <b>{html.escape(new_title)}</b>!",
                parse_mode="HTML",
            )

        asyncio.create_task(
            _bg_record_game_win(
                user_id=user.id,
                first_name=user.first_name,
                username=user.username,
                word=data["secret"],
                length=word_len,
                used=data["used"],
                elapsed_seconds=elapsed,
                chat_id=chat_id,
            )
        )
        if assist_awards:
            async def _bg_assists() -> None:
                for a_uid, a_xp in assist_awards:
                    try:
                        await award_wordyan_clue_assist(a_uid, None, None, word_len, a_xp)
                        invalidate_wordyan_caches(a_uid)
                    except Exception:
                        logger.exception("Clue assist award failed for %s", a_uid)
            asyncio.create_task(_bg_assists())

    elif status == "LOSS":
        await state.clear()
        invalidate_wordyan_caches(user.id)
        player_tag = f"@{html.escape(user.username)}" if user.username else html.escape(user.first_name or "Player")
        word_len = data["word_len"]
        board_text = format_wordyan_board(data["guesses"], word_len, data["used"], include_footer=False)
        reply_text = format_wordyan_loss(
            board_text=board_text,
            player_tag=player_tag,
            secret_word=data["secret"],
            used=data["used"],
            max_guesses=WORDYAN_MAX_GUESSES,
        )
        await message.reply(
            reply_text,
            reply_markup=get_wordyan_end_kb(word_len),
            parse_mode="HTML",
        )
        asyncio.create_task(
            _bg_record_game_loss(user.id, user.first_name, user.username, length=word_len)
        )
