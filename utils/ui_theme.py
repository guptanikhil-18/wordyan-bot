"""
utils/ui_theme.py
-----------------
Centralized Telegram HTML UI theme, typography, and layout builders for WORDYAN PLAY.
Pure lightweight HTML (parse_mode="HTML") + Unicode formatting only.
All user-supplied text is escaped via html.escape().
"""

import html
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from aiogram.types import InlineKeyboardButton

# ==============================================================================
# VISUAL DIRECTION & ACCENT TOKENS
# ==============================================================================

DIVIDER: str = "━━━━━━━━━━━━━━━━"
SUB_DIVIDER: str = "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈"

ACCENT_PURPLE: str = "🟣"
ACCENT_BLUE: str = "🔷"
ACCENT_BOLT: str = "⚡"
ACCENT_CROWN: str = "👑"
ACCENT_DIAMOND: str = "🔹"

WORDYAN_MAX_VISIBLE_ROWS: int = 15


def esc(value: Any) -> str:
    """Safely escapes any user-supplied text for Telegram HTML."""
    return html.escape("" if value is None else str(value))


def trunc(text: Any, max_len: int = 18) -> str:
    """Normalizes, truncates to max_len, and HTML-escapes the result."""
    clean = " ".join(("" if text is None else str(text)).split())
    if max_len > 1 and len(clean) > max_len:
        clean = clean[: max_len - 1] + "…"
    elif max_len >= 0 and len(clean) > max_len:
        clean = clean[:max_len]
    return html.escape(clean)


def get_streak_rank(streak: int) -> str:
    """Returns the exact 8-tier streak rank label from current consecutive days."""
    days = max(0, int(streak or 0))
    if days >= 120:
        return "🐦‍🔥 Phoenix"
    if days >= 60:
        return "🌌 Supernova"
    if days >= 30:
        return "☀️ Inferno"
    if days >= 15:
        return "🌋 Wildfire"
    if days >= 8:
        return "☄️ Blaze"
    if days >= 4:
        return "🔥 Flame"
    if days >= 1:
        return "✨ Spark"
    return "🧊 Cold"


def _format_streak_lines(streak: int, best_streak: int) -> str:
    s_days = max(0, int(streak or 0))
    b_days = max(s_days, int(best_streak or 0))
    s_unit = "day" if s_days == 1 else "days"
    b_unit = "day" if b_days == 1 else "days"
    rank_label = get_streak_rank(s_days)
    return (
        f"🔥 <b>Streak:</b> <code>{s_days} {s_unit}</code> · <i>{rank_label}</i>\n"
        f"🏅 <b>Best Streak:</b> <code>{b_days} {b_unit}</code>"
    )


def progress_bar(current: int, target: int, width: int = 10) -> str:
    """Renders a crisp 10-segment dark-gaming progress bar (e.g. ▰▰▰▰▰▱▱▱▱▱)."""
    if target <= 0:
        return "▰" * width
    ratio = max(0.0, min(1.0, current / target))
    filled = round(ratio * width)
    return ("▰" * filled) + ("▱" * (width - filled))


def _truncate_name(name: str, max_len: int = 14) -> str:
    clean = " ".join((name or "Player").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1] + "…"


def _strip_leading_emoji(title: str) -> str:
    """Strips leading non-ASCII/symbol prefix from rank titles for clean typography."""
    clean = (title or "").strip()
    while clean and not clean[0].isalnum():
        clean = clean[1:].lstrip()
    return clean or (title or "").strip()


def resolve_display_name(row: Dict[str, Any], fallback_idx: Optional[int] = None) -> str:
    """
    Resolves player display name:
    full_name / first_name -> @username -> Player #<id_suffix> -> Player <idx>.
    Never renders '@-' or '-'.
    """
    for key in ("full_name", "first_name"):
        val = (row.get(key) or "").strip()
        if val and val not in ("-", "@-"):
            return val

    uname = (row.get("username") or "").strip().lstrip("@")
    if uname and uname != "-":
        return uname

    uid = row.get("user_id")
    if uid is not None:
        return f"Player #{str(uid)[-4:]}"
    if fallback_idx is not None:
        return f"Player {fallback_idx}"
    return "Player"


def format_identity_lines(
    display_name: str,
    username: Optional[str] = None,
    user_id: Optional[int] = None,
) -> List[str]:
    """Builds the standardized identity header block (Name + Username line + UID)."""
    clean_name = (display_name or "Player").strip()
    if clean_name in ("-", "@-"):
        clean_name = f"Player #{str(user_id)[-4:]}" if user_id is not None else "Player"

    clean_user = (username or "").strip().lstrip("@")
    if clean_user and clean_user != "-":
        username_line = f"👤 <b>Username:</b> <code>{trunc(f'@{clean_user}', 18)}</code>"
    else:
        username_line = "👤 <b>Username:</b> <i>No username</i>"

    lines = [
        f"{ACCENT_CROWN} <b>{trunc(clean_name, 18)}</b>",
        username_line,
    ]
    if user_id is not None:
        lines.append(f"🆔 <b>UID:</b> <code>{user_id}</code>")
    return lines


def build_pagination_row(
    prefix: str,
    page: int,
    total_pages: int,
    extra: str = "",
) -> List[InlineKeyboardButton]:
    """
    Standardized pagination row: ◀ Prev | Page X/Y | Next ▶
    Preserves caller callback prefix format.
    """
    total_pages = max(1, total_pages)
    page = max(1, min(page, total_pages))
    prev_page = max(1, page - 1)
    next_page = min(total_pages, page + 1)
    suffix = f"_{extra}" if extra else ""
    return [
        InlineKeyboardButton(text="◀ Prev", callback_data=f"{prefix}_{prev_page}{suffix}"),
        InlineKeyboardButton(text=f"Page {page}/{total_pages}", callback_data=f"{prefix}_noop{suffix}"),
        InlineKeyboardButton(text="Next ▶", callback_data=f"{prefix}_{next_page}{suffix}"),
    ]


# ==============================================================================
# UNIFIED REPLY, ALERT & FEEDBACK CARDS
# ==============================================================================

def format_game_feedback(
    icon: str,
    title: str,
    detail: str,
    subject: Optional[str] = None,
    multiline: bool = False,
) -> str:
    """
    Centralized 1-3 line HTML reply card.
    `title` and `subject` are escaped via esc(); `detail` may contain safe inline
    HTML such as <code>...</code> (any user-supplied values inside `detail`
    must be escaped by the caller via esc()).
    """
    head = f"{icon} <b>{esc(title)}</b>"
    if subject is not None and str(subject).strip():
        head = f"{head} · <code>{esc(subject)}</code>"
        return f"{head}\n<i>{detail}</i>"
    sep = "\n" if multiline else " · "
    return f"{head}{sep}<i>{detail}</i>"


def format_rule_warning(
    title: str,
    detail: str,
    subject: Optional[str] = None,
) -> str:
    """Validation / rule rejection card (invalid word, banned letter, wrong length)."""
    return format_game_feedback("⚠️", title, detail, subject=subject)


def format_notice(
    title: str,
    detail: str,
    icon: str = "⏳",
    subject: Optional[str] = None,
    multiline: bool = False,
) -> str:
    """Cooldown / rate-limit / turn-lock / informational notice card."""
    return format_game_feedback(icon, title, detail, subject=subject, multiline=multiline)


def format_success(
    title: str,
    detail: str,
    subject: Optional[str] = None,
    multiline: bool = False,
) -> str:
    """Success / action confirmation card."""
    return format_game_feedback("✅", title, detail, subject=subject, multiline=multiline)


def format_error(
    title: str,
    detail: str,
    icon: str = "🚫",
    subject: Optional[str] = None,
    multiline: bool = False,
) -> str:
    """Permission / restriction / error card."""
    return format_game_feedback(icon, title, detail, subject=subject, multiline=multiline)


def format_fast_feedback(icon: str, subject: str, reason: str) -> str:
    """Strict 1-line gameplay rejection feedback (e.g., ❌ <b>CRINGE</b> — not in dictionary)."""
    return f"{icon} <b>{esc(subject)}</b> — {reason}"


# ==============================================================================
# UNIFIED VICTORY / DEFEAT CARD
# ==============================================================================

def format_victory_card(
    badge: str,
    game_title: str,
    winner_label: str,
    winner_value: str,
    answer_label: str,
    answer_value: str,
    stats_lines: Sequence[str],
    xp_lines: Sequence[str],
    footer: str = "",
) -> str:
    """
    Unified Victory / Defeat hierarchy inside a single <blockquote>:
    Badge + Game -> Winner -> Answer/Word -> Stats -> XP Breakdown.
    """
    body_lines = [
        f"{ACCENT_CROWN} <b>{winner_label}:</b> {winner_value}",
        f"{ACCENT_BLUE} <b>{answer_label}:</b> <code>{esc(answer_value)}</code>",
    ]
    if stats_lines:
        body_lines.append("")
        body_lines.extend(stats_lines)
    if xp_lines:
        body_lines.append("")
        body_lines.extend(xp_lines)
    if footer:
        body_lines.extend(["", footer])
    return (
        f"{badge} <b>{game_title}</b>\n"
        f"{DIVIDER}\n"
        "<blockquote>" + "\n".join(body_lines) + "</blockquote>"
    )


# ==============================================================================
# WORDYAN TEMPLATES
# ==============================================================================

def format_wordyan_board(
    guesses: Sequence[Tuple[str, str]],
    length: int,
    used: int,
    max_guesses: int = 15,
    include_footer: bool = True,
    mode_tag: Optional[str] = None,
    mode_rule: Optional[str] = None,
) -> str:
    """
    Renders the Wordyan board with tiles on the left and uppercase monospace word
    on the right inside a single <blockquote>, showing all guesses made so far.
    """
    left = max(0, max_guesses - used)
    mode_suffix = f" · {esc(mode_tag)}" if mode_tag and mode_tag.lower() != "classic" else ""
    header_lines = [
        f"{ACCENT_PURPLE} <b>WORDYAN</b> · <code>{length}L</code>{mode_suffix}  |  🎯 <b>{used}/{max_guesses}</b>",
    ]
    if mode_rule and mode_tag and mode_tag.lower() != "classic":
        header_lines.append(f"{ACCENT_DIAMOND} <i>{esc(mode_rule)}</i>")
    header_lines.append(DIVIDER)

    board_rows: List[str] = []
    for word, tiles in guesses:
        clean_tiles = (
            tiles.replace(" ", "")
            .replace("🟩", "🟢")
            .replace("🟨", "🟡")
            .replace("🟠", "🟡")
            .replace("⬛", "⚫")
            .replace("⬜", "⚫")
            .replace("⚪", "⚫")
        )
        board_rows.append(f"{clean_tiles} <code>{esc(word.upper())}</code>")

    if include_footer:
        board_rows.extend(["", f"⏳ <i>{left} guesses left</i>"])

    return "\n".join(header_lines) + "\n<blockquote>" + "\n".join(board_rows) + "</blockquote>"


def format_wordyan_start(length: int, max_guesses: int, is_group: bool) -> str:
    group_hint = f"\n{ACCENT_DIAMOND} <i>Anyone in this group can guess!</i>" if is_group else ""
    return (
        f"{ACCENT_PURPLE} <b>WORDYAN</b> · <code>{length}L</code>\n"
        f"{DIVIDER}\n"
        f"<blockquote>🎯 Guess the secret <b>{length}-letter</b> word in <b>{max_guesses}</b> tries.{group_hint}\n"
        f"<i>Type any {length}-letter word to begin!</i></blockquote>"
    )


def format_wordyan_win(
    winner_tag: str,
    secret_word: str,
    used: int,
    max_guesses: int,
    elapsed: float,
    points: int,
    rank_title: str,
    clue_assists: Optional[Sequence[Tuple[str, int]]] = None,
) -> str:
    word_len = len(secret_word)
    xp_lines = [
        f"{ACCENT_BOLT} <b>XP Earned:</b> <b>+{points} XP</b>",
        f"🎖️ <b>Rank:</b> {esc(rank_title)}",
    ]
    if clue_assists:
        xp_lines.append("")
        xp_lines.append("🤝 <b>Clue Assists:</b>")
        for name, a_xp in clue_assists:
            xp_lines.append(f"• {trunc(name, 18)} (<code>+{a_xp} XP</code>)")

    return format_victory_card(
        badge="🏆",
        game_title="WORDYAN VICTORY",
        winner_label="Winner",
        winner_value=winner_tag,
        answer_label="Secret Word",
        answer_value=secret_word.upper(),
        stats_lines=[
            f"🎯 <b>Guesses:</b> <code>{used}/{max_guesses}</code>  |  ⏱️ <b>Time:</b> <code>{elapsed:.1f}s</code>",
        ],
        xp_lines=xp_lines,
        footer=f"💡 Quick replay: <code>/new{word_len}</code> or <code>/st</code>",
    )


def format_wordyan_loss(
    board_text: str,
    player_tag: str,
    secret_word: str,
    used: int,
    max_guesses: int,
) -> str:
    word_len = len(secret_word)
    board_body = board_text
    if "<blockquote>" in board_text and "</blockquote>" in board_text:
        start_idx = board_text.index("<blockquote>") + len("<blockquote>")
        end_idx = board_text.rindex("</blockquote>")
        board_body = board_text[start_idx:end_idx]

    return (
        f"💀 <b>WORDYAN DEFEAT</b> · <code>{word_len}L</code>\n"
        f"{DIVIDER}\n"
        f"<blockquote>{board_body}\n\n"
        f"{ACCENT_CROWN} <b>Player:</b> {player_tag}\n"
        f"{ACCENT_BLUE} <b>Secret Word:</b> <code>{esc(secret_word.upper())}</code>\n"
        f"🎯 <b>Guesses:</b> <code>{used}/{max_guesses}</code>  |  {ACCENT_BOLT} <b>XP:</b> <code>+0 XP</code>\n\n"
        f"💡 Try again with <code>/new{word_len}</code> or <code>/st</code></blockquote>"
    )


# ==============================================================================
# CHAINWORD & /chainstats TEMPLATES
# ==============================================================================

def format_chain_mode_select() -> str:
    return (
        f"{ACCENT_PURPLE} <b>CHAINWORD · SELECT MODE</b>\n"
        f"{DIVIDER}\n"
        f"<blockquote>"
        f"🔥 <b>Classic</b> · <code>20s</code> · Min length +1/round\n"
        f"📏 <b>Elimination</b> · <code>20s</code> · Lowest total eliminated\n"
        f"🚫 <b>Banned Letter</b> · <code>20s</code> · Forbidden letter/round\n"
        f"🎯 <b>Required Letter</b> · <code>20s</code> · Must-use letter/round\n"
        f"⚡ <b>Chaos Mode</b> · <code>15s</code> · Random rule every turn"
        f"</blockquote>"
    )


def format_chain_lobby(
    mode_label: str,
    mode_desc: str,
    host_name: str,
    timeout_sec: int,
    min_players: int,
    player_names: Sequence[str],
) -> str:
    roster_lines = [
        f"<code>{idx:02d}</code> · {ACCENT_CROWN if idx == 1 else ACCENT_DIAMOND} {name}"
        for idx, name in enumerate(player_names, start=1)
    ]
    roster_block = "\n".join(roster_lines) if roster_lines else "<i>Waiting for players…</i>"
    return (
        f"{ACCENT_PURPLE} <b>CHAINWORD LOBBY</b>\n"
        f"{DIVIDER}\n"
        f"<blockquote>"
        f"{ACCENT_BLUE} <b>Mode:</b> {mode_label}\n"
        f"<i>{esc(mode_desc)}</i>\n"
        f"{ACCENT_CROWN} <b>Host:</b> {host_name}  |  ⏱️ <code>{timeout_sec}s</code> (Min {min_players})\n\n"
        f"👥 <b>Roster ({len(player_names)}):</b>\n"
        f"{roster_block}\n\n"
        f"Tap <b>✅ Join</b> or send <code>/join</code> (<code>/flee</code> to leave)"
        f"</blockquote>"
    )


def format_chain_start(
    mode_label: str,
    time_limit: int,
    start_word: str,
    order_text: str,
) -> str:
    return (
        f"{ACCENT_BOLT} <b>CHAINWORD MATCH LIVE</b>\n"
        f"{DIVIDER}\n"
        f"<blockquote>"
        f"{ACCENT_BLUE} <b>Mode:</b> {mode_label} (<code>{time_limit}s/turn</code>)\n"
        f"🏁 <b>Start Word:</b> <code>{esc(start_word)}</code>\n"
        f"👥 <b>Order:</b> {order_text}"
        f"</blockquote>"
    )


def format_chain_turn(
    mode_label: str,
    round_num: int,
    player_tag: str,
    current_word: str,
    needed_start: str,
    constraint_lines: str,
    time_limit: int,
    is_chaos: bool = False,
) -> str:
    chaos_badge = f"  |  {ACCENT_BOLT} <b>CHAOS</b>" if is_chaos else ""
    return (
        f"{ACCENT_PURPLE} <b>CHAINWORD</b> · {mode_label} · <code>R{round_num}</code>{chaos_badge}\n"
        f"{DIVIDER}\n"
        f"<blockquote>"
        f"👤 <b>Turn:</b> {player_tag}\n"
        f"🔤 <b>Last Word:</b> <code>{esc(current_word)}</code>  ➡️  Start with <b>[ {esc(needed_start)} ]</b>\n\n"
        f"{constraint_lines}\n"
        f"⏱️ <b>Timer:</b> <code>{time_limit}s</code>"
        f"</blockquote>"
    )


def format_chain_victory(
    is_tie: bool,
    has_winners: bool,
    reason_banner: str,
    winner_line: str,
    mode_label: str,
    total_words: int,
    rounds_played: int,
    longest_line: str,
    summary_lines: Sequence[str],
) -> str:
    if has_winners:
        header = "🤝 <b>CHAINWORD VICTORY · TIE</b>" if is_tie else "🏆 <b>CHAINWORD VICTORY</b>"
    else:
        header = "💀 <b>CHAINWORD MATCH OVER</b>"

    return (
        f"{header}\n"
        f"{DIVIDER}\n"
        f"<blockquote>"
        f"{reason_banner}\n"
        f"{winner_line}\n"
        f"{ACCENT_BLUE} <b>Mode:</b> {mode_label}\n"
        f"🔗 <b>Chained:</b> <code>{total_words}</code> words (<code>{rounds_played}</code> rounds)\n"
        f"📏 <b>Longest:</b> {longest_line}\n\n"
        f"📊 <b>Standings:</b>\n"
        + "\n".join(summary_lines)
        + f"\n\n💡 Start a new match anytime with <code>/chain</code>!"
        f"</blockquote>"
    )


def format_chainstats_card(
    display_name: str,
    total_played: int,
    total_wins: int,
    win_rate: str,
    words_played: int,
    longest_word: str,
    mode_rows: Sequence[Tuple[str, int, int]],
    username: Optional[str] = None,
    user_id: Optional[int] = None,
    streak: int = 0,
    best_streak: int = 0,
) -> str:
    """
    Renders /chainstats with a single unified <blockquote> container.
    mode_rows: list of (label, played, wins).
    """
    losses = max(0, total_played - total_wins)
    id_block = "\n".join(format_identity_lines(display_name, username=username, user_id=user_id))
    row_lines = [
        f"{ACCENT_DIAMOND} <b>{esc(label)}:</b> <code>{wins:,} Win{'s' if wins != 1 else ''} · {played:,} Played</code>"
        for label, played, wins in mode_rows
    ]
    rows_block = "\n".join(row_lines)
    streak_block = _format_streak_lines(streak, best_streak)
    safe_longest = trunc(longest_word or "—", 18) if longest_word and longest_word != "—" else "—"

    return (
        f"{ACCENT_PURPLE} <b>CHAINWORD STATS</b>\n"
        f"{DIVIDER}\n"
        f"{id_block}\n"
        f"<blockquote>🎮 <b>Matches Played:</b> <code>{total_played:,}</code>\n"
        f"🏆 <b>Win Rate:</b> <code>{win_rate}</code> <i>({total_wins:,}W / {losses:,}L)</i>\n"
        f"🔤 <b>Words Played:</b> <code>{words_played:,}</code>\n"
        f"📏 <b>Longest Word:</b> <code>{safe_longest}</code>\n"
        f"{streak_block}\n\n"
        f"📊 <b>Mode Breakdown</b>\n"
        f"{rows_block}</blockquote>"
    )


# ==============================================================================
# ABACUS (SOLO & BATTLE ROYALE) TEMPLATES
# ==============================================================================

def format_abacus_question(
    level: int,
    difficulty_name: str,
    question_text: str,
    time_limit: int,
    xp_reward: int,
) -> str:
    return (
        f"{ACCENT_BLUE} <b>ABACUS</b> · <code>Q{level} · {esc(difficulty_name.upper())}</code>\n"
        f"{DIVIDER}\n"
        f"<blockquote>🧮  <b><code>{esc(question_text)}</code></b></blockquote>\n"
        f"⏱ <b>{time_limit}s</b>  |  {ACCENT_BOLT} <b>+{xp_reward:,} XP</b>"
    )


def format_abacus_timeout(q_level: int, solved_eq: str) -> str:
    return (
        f"⏰ <b>TIME'S UP · Q{q_level}</b>\n"
        f"{DIVIDER}\n"
        f"{ACCENT_BLUE} <b>Solved:</b> <code>{esc(solved_eq)}</code>\n"
        f"🎯 <b>Round Reached:</b> <code>Q{q_level}</code>\n"
        f"{DIVIDER}\n"
        f"💡 Tap below or run <code>/game</code> to retry, or <code>/room</code> for Battle Royale!"
    )


def format_abacus_solo_win(
    is_complete: bool,
    max_round: int,
    q_level: int,
    solver_display: str,
    solved_eq: str,
    speed_str: str,
    xp_gain: int,
    total_correct: Optional[int] = None,
) -> str:
    correct_line = f"📚 <b>Total Solved:</b> <code>{total_correct:,}</code>" if total_correct is not None else ""
    if is_complete:
        stats = [f"⚡ <b>Speed:</b> <code>{speed_str}</code>"]
        if correct_line:
            stats.append(correct_line)
        return format_victory_card(
            badge="👑",
            game_title=f"ABACUS Q1–Q{max_round} CHAMPION",
            winner_label="Solver",
            winner_value=solver_display,
            answer_label="Final Equation",
            answer_value=solved_eq,
            stats_lines=stats,
            xp_lines=[f"{ACCENT_BOLT} <b>XP Earned:</b> <b>+{xp_gain:,} XP</b>"],
            footer=f"🎉 Entire Q1–Q{max_round} gauntlet cleared! Play again with <code>/game</code> or <code>/room</code>.",
        )

    extra = f"\n{correct_line}" if correct_line else ""
    return (
        f"{ACCENT_BOLT} <b>CORRECT</b> · <code>Q{q_level}</code>\n"
        f"{DIVIDER}\n"
        f"{ACCENT_CROWN} <b>Solver:</b> {solver_display}\n"
        f"{ACCENT_BLUE} <b>Solved:</b> <code>{esc(solved_eq)}</code>\n"
        f"⏱ <b>Time:</b> <code>{speed_str}</code>  |  {ACCENT_BOLT} <b>+{xp_gain:,} XP</b>{extra}\n"
        f"{SUB_DIVIDER}\n"
        f"➡️ <i>Next round incoming...</i>"
    )


def format_abacus_summit_poster(
    solver_display: str,
    solved_eq: str,
    speed_str: str,
    xp_gain: int,
    full_clears: int,
    total_correct: Optional[int] = None,
) -> str:
    """Epic English Victory Poster for completing the full 1->30 Abacus Summit."""
    solves_line = (
        f"📊 <b>Career Solves:</b> <code>{total_correct:,}</code>  |  "
        if total_correct is not None
        else ""
    )
    return (
        f"🏔️ <b>ABACUS 30/30 SUMMIT CLEAR!</b>\n"
        f"{DIVIDER}\n"
        f"<blockquote>👑 <b>Summit Champion:</b> {solver_display}\n"
        f"🧮 <b>Final Equation:</b> <code>{esc(solved_eq)}</code>\n\n"
        f"⚡ <b>Final Solve Speed:</b> <code>{speed_str}</code>\n"
        f"✨ <b>Round 30 Reward:</b> <b>+{xp_gain:,} XP</b>\n"
        f"{solves_line}🏅 <b>30/30 Gauntlet Clears:</b> <code>{full_clears:,}</code>\n\n"
        f"<i>Conquered all 30 rounds from Q1 to Q30 in a single unbroken run!</i></blockquote>"
    )


def format_br_lobby(
    host_name: str,
    player_names: Sequence[str],
    waiting_note: str = "Tap <b>Join Room</b> below to enter!",
) -> str:
    roster_lines = [
        f"<code>{idx:02d}</code> · {ACCENT_CROWN if idx == 1 else ACCENT_DIAMOND} {name}"
        for idx, name in enumerate(player_names, start=1)
    ]
    roster_block = "\n".join(roster_lines) if roster_lines else "<i>Empty</i>"
    return (
        f"{ACCENT_CROWN} <b>BATTLE ROYALE LOBBY</b>\n"
        f"{DIVIDER}\n"
        f"🎯 <b>Mode:</b> Elimination (Last Player Standing)\n"
        f"{ACCENT_CROWN} <b>Host:</b> {host_name}\n"
        f"{SUB_DIVIDER}\n"
        f"👥 <b>Roster ({len(player_names)}):</b>\n"
        f"{roster_block}\n"
        f"{DIVIDER}\n"
        f"{waiting_note}"
    )


def format_br_round_start(label: str, alive_names: str, alive_count: int) -> str:
    return (
        f"{ACCENT_PURPLE} <b>ROUND START · {esc(label)}</b>\n"
        f"{DIVIDER}\n"
        f"🛡️ <b>Alive ({alive_count}):</b> {alive_names}"
    )


def format_br_turn(
    player_tag: str,
    current_level: int,
    difficulty_name: str,
    question_text: str,
    time_limit: int,
    xp_reward: int,
) -> str:
    return (
        f"{ACCENT_BLUE} <b>BATTLE ROYALE</b> · <code>Q{current_level} · {esc(difficulty_name.upper())}</code>\n"
        f"{DIVIDER}\n"
        f"👤 <b>Turn:</b> {player_tag}\n"
        f"<blockquote>🧮  <b><code>{esc(question_text)}</code></b></blockquote>\n"
        f"⏱ <b>{time_limit}s</b>  |  {ACCENT_BOLT} <b>+{xp_reward:,} XP</b>"
    )


def format_br_podium(
    title: str,
    subtitle: str,
    champion_line: str,
    runner_up_line: str,
    rounds_survived: int,
    fastest_summary: str,
    xp_line: str,
    finalist_lines: Optional[Sequence[str]] = None,
    footer: str = "💡 Rehost the arena anytime with <code>/room</code>!",
) -> str:
    lines = [
        f"🏆 <b>{title}</b>",
        DIVIDER,
    ]
    if subtitle:
        lines.append(subtitle)
    lines.append(champion_line)
    if runner_up_line:
        lines.append(runner_up_line.rstrip("\n"))
    lines.extend([
        SUB_DIVIDER,
        f"🛡️ <b>Rounds Survived:</b> <code>{rounds_survived}</code>",
        f"{ACCENT_BOLT} <b>Fastest Solve:</b> {fastest_summary}",
        xp_line,
    ])
    if finalist_lines:
        lines.append(SUB_DIVIDER)
        lines.append("⏱️ <b>Finalist Times:</b>")
        lines.extend(finalist_lines)
    lines.extend([DIVIDER, footer])
    return "\n".join(lines)


# ==============================================================================
# PROFILE & LEADERBOARD TEMPLATES
# ==============================================================================

def _mode_req_line(label: str, current_xp: int, req_xp: int, left_xp: int) -> str:
    if left_xp <= 0 or current_xp >= req_xp:
        return f"✅ <b>{label}:</b> <code>{current_xp:,} / {req_xp:,} XP</code> <i>(Done)</i>"
    return f"🔸 <b>{label}:</b> <code>{current_xp:,} / {req_xp:,} XP</code> <i>({left_xp:,} left)</i>"


def format_wordyan_profile(
    header_name: str,
    global_rank: int,
    prog: Dict[str, Any],
    total_points: int,
    p4: int,
    w4: int,
    p5: int,
    w5: int,
    p6: int,
    w6: int,
    username: Optional[str] = None,
    user_id: Optional[int] = None,
    streak: int = 0,
    best_streak: int = 0,
) -> str:
    rank_num = int(prog.get("rank", 1))
    curr_tier = _strip_leading_emoji(prog.get("title", "Newbie"))
    id_block = "\n".join(format_identity_lines(header_name, username=username, user_id=user_id))
    streak_block = _format_streak_lines(streak, best_streak)

    mode_rows = "\n".join([
        f"{ACCENT_DIAMOND} <b>4 Letter:</b> <code>{w4:,} Win{'s' if w4 != 1 else ''} · {p4:,} XP</code>",
        f"{ACCENT_DIAMOND} <b>5 Letter:</b> <code>{w5:,} Win{'s' if w5 != 1 else ''} · {p5:,} XP</code>",
        f"{ACCENT_DIAMOND} <b>6 Letter:</b> <code>{w6:,} Win{'s' if w6 != 1 else ''} · {p6:,} XP</code>",
    ])

    if prog["is_max"]:
        tier_progress_block = (
            f"🎯 <b>Max Tier Reached</b> (Lv.{rank_num:02d})\n"
            f"<code>{progress_bar(1, 1)}</code> <b>100%</b>"
        )
        details_block = (
            f"📊 <b>Mode Breakdown</b>\n"
            f"{mode_rows}"
        )
    else:
        t_req = prog["next_total_req"]
        m_req = prog["next_mode_req"]
        bar = progress_bar(total_points, t_req)
        pct = min(100, int((total_points / t_req) * 100)) if t_req > 0 else 100
        next_tier = _strip_leading_emoji(prog.get("next_title", ""))
        xp_left = max(0, int(prog.get("total_left", max(0, t_req - total_points))))
        tier_progress_block = (
            f"🎯 <b>Next Tier · {esc(next_tier)}</b>\n"
            f"<code>{bar}</code> <b>{pct}%</b>\n"
            f"<code>{total_points:,} / {t_req:,} XP</code> · <i>{xp_left:,} XP left</i>"
        )
        req_lines = "\n".join([
            _mode_req_line("4L Mode", p4, m_req, int(prog.get("left_4l", max(0, m_req - p4)))),
            _mode_req_line("5L Mode", p5, m_req, int(prog.get("left_5l", max(0, m_req - p5)))),
            _mode_req_line("6L Mode", p6, m_req, int(prog.get("left_6l", max(0, m_req - p6)))),
        ])
        details_block = (
            f"📋 <b>Promotion Requirements</b>\n"
            f"{req_lines}\n\n"
            f"📊 <b>Mode Breakdown</b>\n"
            f"{mode_rows}"
        )

    return (
        f"{ACCENT_PURPLE} <b>WORDYAN PROFILE</b> · <code>LVL {rank_num:02d}</code>\n"
        f"{DIVIDER}\n"
        f"{id_block}\n"
        f"🏆 <b>GLOBAL RANK:</b> <code>#{global_rank:02d}</code>\n"
        f"<blockquote>{ACCENT_BOLT} <b>Total XP:</b> <code>{total_points:,} XP</code>\n"
        f"🎖 <b>Current Tier:</b> {esc(curr_tier)} (Lv.{rank_num:02d})\n"
        f"{streak_block}\n\n"
        f"{tier_progress_block}\n\n"
        f"{details_block}</blockquote>"
    )


def format_abacus_profile(
    safe_name: str,
    rank: int,
    badge: str,
    level: int,
    total_xp: int,
    next_xp: int,
    xp_needed: int,
    correct_answers: int,
    mp_played: int,
    mp_wins: int,
    win_rate: str,
    username: Optional[str] = None,
    user_id: Optional[int] = None,
    next_badge: Optional[str] = None,
    is_max: bool = False,
    streak: int = 0,
    best_streak: int = 0,
    full_clears: int = 0,
) -> str:
    bar = progress_bar(total_xp, next_xp) if next_xp > 0 else progress_bar(1, 1)
    pct = min(100, int((total_xp / next_xp) * 100)) if next_xp > 0 else 100
    curr_tier = _strip_leading_emoji(badge)
    next_lvl = level + 1
    id_block = "\n".join(format_identity_lines(safe_name, username=username, user_id=user_id))
    streak_block = _format_streak_lines(streak, best_streak)

    if is_max or (xp_needed <= 0 and total_xp >= next_xp):
        next_block = (
            f"📈 <b>Max Rank Reached</b> (Lv.{level:02d})\n"
            f"<code>{progress_bar(1, 1)}</code> <b>100%</b>"
        )
    else:
        next_title = _strip_leading_emoji(next_badge or "")
        next_suffix = f" ({esc(next_title)})" if next_title else ""
        next_block = (
            f"📈 <b>Next Rank · LVL {next_lvl:02d}{next_suffix}</b>\n"
            f"<code>{bar}</code> <b>{pct}%</b>\n"
            f"<code>{total_xp:,} / {next_xp:,} XP</code> · <i>{xp_needed:,} XP left</i>"
        )

    return (
        f"{ACCENT_BLUE} <b>ABACUS PROFILE</b> · <code>LVL {level:02d}</code>\n"
        f"{DIVIDER}\n"
        f"{id_block}\n"
        f"🏆 <b>GLOBAL RANK:</b> <code>#{rank:02d}</code>\n"
        f"<blockquote>{ACCENT_BOLT} <b>Total XP:</b> <code>{total_xp:,} XP</code>\n"
        f"🎖 <b>Current Rank:</b> {esc(curr_tier)} (Lv.{level:02d})\n"
        f"{streak_block}\n\n"
        f"{next_block}\n\n"
        f"📊 <b>Career Stats</b>\n"
        f"{ACCENT_DIAMOND} <b>Solo Solved:</b> <code>{correct_answers:,}</code>\n"
        f"{ACCENT_DIAMOND} <b>BR Matches:</b> <code>{mp_played:,}</code>\n"
        f"{ACCENT_DIAMOND} <b>BR Wins:</b> <code>{mp_wins:,}</code> <i>({win_rate})</i>\n"
        f"🏅 <b>30/30 Gauntlet Clears:</b> <code>{full_clears:,}</code></blockquote>"
    )


def format_wordyan_leaderboard(
    title_time: str,
    mode_title: str,
    rows: Sequence[Dict[str, Any]],
    viewer_rank: Optional[int] = None,
    viewer_xp: Optional[int] = None,
) -> str:
    lines = [
        f"{ACCENT_PURPLE} <b>WORDYAN LEADERBOARD</b>",
        f"<code>{esc(title_time)} · {esc(mode_title)}</code>",
        DIVIDER,
    ]
    if not rows:
        lines.append("<blockquote><i>No scores recorded in this category yet.</i></blockquote>")
    else:
        medals = ["🥇", "🥈", "🥉"]
        podium_lines: List[str] = []
        rest_lines: List[str] = []
        for idx, r in enumerate(rows, start=1):
            name = resolve_display_name(r, fallback_idx=idx)
            score = int(r.get("score", 0))
            wins = int(r.get("wins", 0))
            if idx <= 3:
                podium_lines.append(
                    f"{medals[idx - 1]} <b>{esc(name)}</b> — <code>{score:,} XP · {wins}W</code>"
                )
            else:
                rest_lines.append(
                    f"<code>{idx:02d}</code> · <b>{esc(name)}</b> — <code>{score:,} XP · {wins}W</code>"
                )
        board_body = "\n".join(podium_lines)
        if rest_lines:
            board_body += "\n\n" + "\n".join(rest_lines)
        lines.append(f"<blockquote>{board_body}</blockquote>")

    if viewer_rank and viewer_rank > 0:
        xp_part = f" · <code>{viewer_xp:,} XP</code>" if viewer_xp is not None else ""
        lines.append(f"📍 <b>YOUR POSITION:</b> <code>#{viewer_rank:02d}</code>{xp_part}")
    else:
        lines.append("📍 <b>YOUR POSITION:</b> <i>Unranked</i>")
    return "\n".join(lines)


def format_abacus_leaderboard(
    rows: Sequence[Dict[str, Any]],
    calc_level_fn: Callable[[int], int],
    get_badge_fn: Callable[[int], str],
    viewer_rank: Optional[int] = None,
    viewer_xp: Optional[int] = None,
) -> str:
    lines = [
        f"{ACCENT_BLUE} <b>ABACUS LEADERBOARD</b>",
        "<code>GLOBAL · ALL TIME</code>",
        DIVIDER,
    ]
    if not rows:
        lines.append("<blockquote><i>No players on the leaderboard yet!</i></blockquote>")
    else:
        medals = ["🥇", "🥈", "🥉"]
        podium_lines: List[str] = []
        rest_lines: List[str] = []
        for idx, row in enumerate(rows, start=1):
            xp = int(row.get("total_xp", 0))
            lvl = calc_level_fn(xp)
            name = resolve_display_name(row, fallback_idx=idx)
            if idx <= 3:
                podium_lines.append(
                    f"{medals[idx - 1]} <b>{esc(name)}</b> · <code>Lv.{lvl}</code> — <code>{xp:,} XP</code>"
                )
            else:
                rest_lines.append(
                    f"<code>{idx:02d}</code> · <b>{esc(name)}</b> · <code>Lv.{lvl}</code> — <code>{xp:,} XP</code>"
                )
        board_body = "\n".join(podium_lines)
        if rest_lines:
            board_body += "\n\n" + "\n".join(rest_lines)
        lines.append(f"<blockquote>{board_body}</blockquote>")

    if viewer_rank and viewer_rank > 0:
        xp_part = f" · <code>{viewer_xp:,} XP</code>" if viewer_xp is not None else ""
        lines.append(f"📍 <b>YOUR POSITION:</b> <code>#{viewer_rank:02d}</code>{xp_part}")
    else:
        lines.append("📍 <b>YOUR POSITION:</b> <i>Unranked</i>")
    return "\n".join(lines)


def format_banlist_card(
    rows: Sequence[Dict[str, Any]],
    total_banned: int,
    page: int,
    total_pages: int,
) -> str:
    """Renders the DM-only /banlist card with escaped identities and no <pre>."""
    lines = [
        f"🚫 <b>BANNED USERS</b> · <code>{total_banned}</code>",
        DIVIDER,
    ]
    if not rows:
        lines.append("✅ <i>No users are currently banned.</i>")
    else:
        for idx, r in enumerate(rows, start=1):
            uid = r["user_id"]
            uname = r.get("username")
            fname = r.get("first_name")
            name_str = f"@{uname}" if uname else (fname or f"User {uid}")
            created_at = r.get("created_at")
            date_str = ""
            if created_at:
                try:
                    date_str = f" · <code>{created_at.strftime('%Y-%m-%d')}</code>"
                except Exception:
                    pass
            reason = r.get("ban_reason") or r.get("reason")
            reason_str = f"\n   <i>Reason: {esc(reason)}</i>" if reason else ""
            lines.append(
                f"{ACCENT_DIAMOND} <b>{esc(name_str)}</b> · <code>{uid}</code>{date_str}{reason_str}"
            )
    lines.append(DIVIDER)
    lines.append(f"📄 <b>Page:</b> <code>{page}/{total_pages}</code>  |  <i>Tap below to unban</i>")
    return "\n".join(lines)
