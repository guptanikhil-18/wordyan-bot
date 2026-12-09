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

WORDYAN_MAX_VISIBLE_ROWS: int = 10


def esc(value: Any) -> str:
    """Safely escapes any user-supplied text for Telegram HTML."""
    return html.escape("" if value is None else str(value))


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
    Unified Victory / Defeat hierarchy:
    Badge + Game -> Winner -> Answer/Word -> Stats -> XP Breakdown.
    """
    lines = [
        f"{badge} <b>{game_title}</b>",
        DIVIDER,
        f"{ACCENT_CROWN} <b>{winner_label}:</b> {winner_value}",
        f"{ACCENT_BLUE} <b>{answer_label}:</b> <code>{esc(answer_value)}</code>",
    ]
    if stats_lines:
        lines.append(SUB_DIVIDER)
        lines.extend(stats_lines)
    if xp_lines:
        lines.append(SUB_DIVIDER)
        lines.extend(xp_lines)
    lines.append(DIVIDER)
    if footer:
        lines.append(footer)
    return "\n".join(lines)


# ==============================================================================
# WORDYAN TEMPLATES
# ==============================================================================

def format_wordyan_board(
    guesses: Sequence[Tuple[str, str]],
    length: int,
    used: int,
    max_guesses: int = 30,
    include_footer: bool = True,
    mode_tag: Optional[str] = None,
    mode_rule: Optional[str] = None,
) -> str:
    """
    Renders the Wordyan board with tiles on the left and uppercase monospace word
    on the right, showing only the last 10 guesses for mobile clarity.
    """
    left = max(0, max_guesses - used)
    mode_suffix = f" · {esc(mode_tag)}" if mode_tag and mode_tag.lower() != "classic" else ""
    header_lines = [
        f"{ACCENT_PURPLE} <b>WORDYAN</b> · <code>{length}L</code>{mode_suffix}  |  🎯 <b>{used}/{max_guesses}</b>",
    ]
    if mode_rule and mode_tag and mode_tag.lower() != "classic":
        header_lines.append(f"{ACCENT_DIAMOND} <i>{esc(mode_rule)}</i>")
    header_lines.append(DIVIDER)

    visible = list(guesses[-WORDYAN_MAX_VISIBLE_ROWS:])
    hidden_count = max(0, len(guesses) - len(visible))

    board_rows: List[str] = []
    if hidden_count > 0:
        board_rows.append(f"<i>⋯ {hidden_count} earlier guess{'es' if hidden_count != 1 else ''}</i>")

    for word, tiles in visible:
        clean_tiles = tiles.replace(" ", "") if " " in tiles and any(c in tiles for c in ("🟢", "🟡", "⚫")) and len(tiles.split()) == len(word) else tiles
        board_rows.append(f"{clean_tiles} <code>{esc(word.upper())}</code>")

    parts = ["\n".join(header_lines), "\n".join(board_rows)]
    if include_footer:
        parts.append(f"{DIVIDER}\n⏳ <i>{left} guesses left</i>")
    return "\n".join(parts)


def format_wordyan_start(length: int, max_guesses: int, is_group: bool) -> str:
    group_hint = f"\n{ACCENT_DIAMOND} <i>Anyone in this group can guess!</i>" if is_group else ""
    return (
        f"{ACCENT_PURPLE} <b>WORDYAN</b> · <code>{length}L</code>\n"
        f"{DIVIDER}\n"
        f"🎯 Guess the secret <b>{length}-letter</b> word in <b>{max_guesses}</b> tries.{group_hint}\n"
        f"<i>Type any {length}-letter word to begin!</i>"
    )


def format_wordyan_win(
    winner_tag: str,
    secret_word: str,
    used: int,
    max_guesses: int,
    elapsed: float,
    points: int,
    rank_title: str,
) -> str:
    word_len = len(secret_word)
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
        xp_lines=[
            f"{ACCENT_BOLT} <b>XP Earned:</b> <b>+{points} XP</b>",
            f"🎖️ <b>Rank:</b> {esc(rank_title)}",
        ],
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
    card = format_victory_card(
        badge="💀",
        game_title="WORDYAN DEFEAT",
        winner_label="Player",
        winner_value=player_tag,
        answer_label="Secret Word",
        answer_value=secret_word.upper(),
        stats_lines=[
            f"🎯 <b>Guesses:</b> <code>{used}/{max_guesses}</code>",
        ],
        xp_lines=[
            f"{ACCENT_BOLT} <b>XP Earned:</b> <code>+0 XP</code>",
        ],
        footer=f"💡 Try again with <code>/new{word_len}</code> or <code>/st</code>",
    )
    return f"{board_text}\n\n{card}"


# ==============================================================================
# CHAINWORD & /chainstats TEMPLATES
# ==============================================================================

def format_chain_mode_select() -> str:
    return (
        f"{ACCENT_PURPLE} <b>CHAINWORD · SELECT MODE</b>\n"
        f"{DIVIDER}\n"
        f"🔥 <b>Classic</b> · <code>20s</code> · Min length +1/round\n"
        f"📏 <b>Elimination</b> · <code>20s</code> · Lowest total eliminated\n"
        f"🚫 <b>Banned Letter</b> · <code>20s</code> · Forbidden letter/round\n"
        f"🎯 <b>Required Letter</b> · <code>20s</code> · Must-use letter/round\n"
        f"⚡ <b>Chaos Mode</b> · <code>15s</code> · Random rule every turn"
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
        f"{ACCENT_BLUE} <b>Mode:</b> {mode_label}\n"
        f"<i>{esc(mode_desc)}</i>\n"
        f"{ACCENT_CROWN} <b>Host:</b> {host_name}  |  ⏱️ <code>{timeout_sec}s</code> (Min {min_players})\n"
        f"{SUB_DIVIDER}\n"
        f"👥 <b>Roster ({len(player_names)}):</b>\n"
        f"{roster_block}\n"
        f"{DIVIDER}\n"
        f"Tap <b>✅ Join</b> or send <code>/join</code> (<code>/flee</code> to leave)"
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
        f"{ACCENT_BLUE} <b>Mode:</b> {mode_label} (<code>{time_limit}s/turn</code>)\n"
        f"🏁 <b>Start Word:</b> <code>{esc(start_word)}</code>\n"
        f"👥 <b>Order:</b> {order_text}"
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
        f"👤 <b>Turn:</b> {player_tag}\n"
        f"🔤 <b>Last Word:</b> <code>{esc(current_word)}</code>  ➡️  Start with <b>[ {esc(needed_start)} ]</b>\n"
        f"{SUB_DIVIDER}\n"
        f"{constraint_lines}\n"
        f"⏱️ <b>Timer:</b> <code>{time_limit}s</code>"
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
        f"{reason_banner}\n"
        f"{winner_line}"
        f"{SUB_DIVIDER}\n"
        f"{ACCENT_BLUE} <b>Mode:</b> {mode_label}\n"
        f"🔗 <b>Chained:</b> <code>{total_words}</code> words (<code>{rounds_played}</code> rounds)\n"
        f"📏 <b>Longest:</b> {longest_line}\n"
        f"{SUB_DIVIDER}\n"
        f"📊 <b>Standings:</b>\n"
        + "\n".join(summary_lines)
        + f"\n{DIVIDER}\n💡 Start a new match anytime with <code>/chain</code>!"
    )


def format_chainstats_card(
    display_name: str,
    total_played: int,
    total_wins: int,
    win_rate: str,
    words_played: int,
    longest_word: str,
    mode_rows: Sequence[Tuple[str, int, int]],
) -> str:
    """
    Renders /chainstats with line-by-line inline <code> alignment (no <pre>).
    mode_rows: list of (label, played, wins).
    """
    row_lines = [
        f"{ACCENT_DIAMOND} <code>{esc(f'{label:<11} {played:>4}P · {wins:>3}W')}</code>"
        for label, played, wins in mode_rows
    ]
    rows_block = "\n".join(row_lines)

    return (
        f"{ACCENT_PURPLE} <b>CHAINWORD STATS</b>\n"
        f"{DIVIDER}\n"
        f"{ACCENT_CROWN} <b>Player:</b> {esc(display_name)}\n"
        f"🎮 <b>Matches:</b> <code>{total_played:,}</code>  |  🏆 <b>Wins:</b> <code>{total_wins:,}</code> (<b>{win_rate}</b>)\n"
        f"🔤 <b>Words:</b> <code>{words_played:,}</code>  |  📏 <b>Best:</b> <code>{esc(longest_word)}</code>\n"
        f"{SUB_DIVIDER}\n"
        f"{rows_block}"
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
) -> str:
    if prog["is_max"]:
        next_block = f"{ACCENT_CROWN} <b>Max Rank Reached!</b>\n<code>{progress_bar(1, 1)}</code> <b>100%</b>"
    else:
        t_req = prog["next_total_req"]
        m_req = prog["next_mode_req"]
        bar = progress_bar(total_points, t_req)
        pct = min(100, int((total_points / t_req) * 100)) if t_req > 0 else 100
        t_status = "✅" if prog["total_left"] == 0 else f"<code>{prog['total_left']:,}</code> left"
        s4 = "✅" if prog["left_4l"] == 0 else f"<code>{prog['left_4l']:,}</code> left"
        s5 = "✅" if prog["left_5l"] == 0 else f"<code>{prog['left_5l']:,}</code> left"
        s6 = "✅" if prog["left_6l"] == 0 else f"<code>{prog['left_6l']:,}</code> left"
        next_block = (
            f"🎯 <b>Next: {esc(prog['next_title'])}</b>\n"
            f"<code>{bar}</code> <b>{pct}%</b>\n"
            f"• Total: <b>{total_points:,}/{t_req:,}</b> ({t_status})\n"
            f"• 4L: <code>{p4:,}/{m_req:,}</code> ({s4})\n"
            f"• 5L: <code>{p5:,}/{m_req:,}</code> ({s5})\n"
            f"• 6L: <code>{p6:,}/{m_req:,}</code> ({s6})"
        )

    mode_rows = "\n".join([
        f"{ACCENT_DIAMOND} <code>{f'4L   {p4:>7,} XP · {w4:>4,}W'}</code>",
        f"{ACCENT_DIAMOND} <code>{f'5L   {p5:>7,} XP · {w5:>4,}W'}</code>",
        f"{ACCENT_DIAMOND} <code>{f'6L   {p6:>7,} XP · {w6:>4,}W'}</code>",
    ])

    return (
        f"{ACCENT_PURPLE} <b>WORDYAN PROFILE</b>\n"
        f"{DIVIDER}\n"
        f"{ACCENT_CROWN} <b>{header_name}</b>\n"
        f"🏆 <b>Global Rank:</b> <code>#{global_rank}</code>  |  🎖️ {esc(prog['title'])}\n"
        f"{ACCENT_BOLT} <b>Total Points:</b> <code>{total_points:,}</code>\n"
        f"{SUB_DIVIDER}\n"
        f"{next_block}\n"
        f"{SUB_DIVIDER}\n"
        f"{mode_rows}"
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
) -> str:
    bar = progress_bar(total_xp, next_xp) if next_xp > 0 else progress_bar(1, 1)
    pct = min(100, int((total_xp / next_xp) * 100)) if next_xp > 0 else 100
    stats_rows = "\n".join([
        f"{ACCENT_DIAMOND} <code>{f'Solo Solved {correct_answers:>10,}'}</code>",
        f"{ACCENT_DIAMOND} <code>{f'BR Matches  {mp_played:>10,}'}</code>",
        f"{ACCENT_DIAMOND} <code>{f'BR Wins     {mp_wins:>5,} ({win_rate})'}</code>",
    ])
    return (
        f"{ACCENT_BLUE} <b>ABACUS PROFILE</b>\n"
        f"{DIVIDER}\n"
        f"{ACCENT_CROWN} <b>{safe_name}</b>\n"
        f"🏆 <b>Global Rank:</b> <code>#{rank}</code>  |  🎖️ {esc(badge)} (<code>Lv.{level}</code>)\n"
        f"{ACCENT_BOLT} <b>Total XP:</b> <code>{total_xp:,}</code>\n"
        f"{SUB_DIVIDER}\n"
        f"📈 <b>Next Level:</b> <code>{next_xp:,} XP</code> (<code>{xp_needed:,}</code> left)\n"
        f"<code>{bar}</code> <b>{pct}%</b>\n"
        f"{SUB_DIVIDER}\n"
        f"{stats_rows}"
    )


def format_wordyan_leaderboard(
    title_time: str,
    mode_title: str,
    rows: Sequence[Dict[str, Any]],
    viewer_rank: Optional[int] = None,
) -> str:
    lines = [
        f"{ACCENT_PURPLE} <b>WORDYAN · {title_time} ({mode_title})</b>",
        DIVIDER,
    ]
    if not rows:
        lines.append("<i>No scores recorded in this category yet.</i>")
    else:
        medals = ["🥇", "🥈", "🥉"]
        row_lines: List[str] = []
        for idx, r in enumerate(rows, start=1):
            raw_name = r["first_name"] or (f"@{r['username']}" if r["username"] else "Player")
            if idx <= 3:
                lines.append(
                    f"{medals[idx - 1]} <b>{esc(raw_name)}</b> — <code>{r['score']:,} pts</code> <i>({r['wins']}w)</i>"
                )
            else:
                short_name = _truncate_name(raw_name, 12)
                row_str = f"#{idx:<2} {short_name:<12} {r['score']:>6,} · {r['wins']:>2}w"
                row_lines.append(f"{ACCENT_DIAMOND} <code>{esc(row_str)}</code>")
        if row_lines:
            lines.append(SUB_DIVIDER)
            lines.extend(row_lines)

    lines.append(DIVIDER)
    if viewer_rank and viewer_rank > 0:
        lines.append(f"📍 <b>YOUR POSITION:</b> <code>#{viewer_rank}</code>")
    else:
        lines.append("📍 <b>YOUR POSITION:</b> <i>Unranked</i>")
    return "\n".join(lines)


def format_abacus_leaderboard(
    rows: Sequence[Dict[str, Any]],
    calc_level_fn: Callable[[int], int],
    get_badge_fn: Callable[[int], str],
    viewer_rank: Optional[int] = None,
) -> str:
    lines = [
        f"{ACCENT_BLUE} <b>ABACUS LEADERBOARD</b>",
        DIVIDER,
    ]
    if not rows:
        lines.append("<i>No players on the leaderboard yet!</i>")
    else:
        medals = ["🥇", "🥈", "🥉"]
        row_lines: List[str] = []
        for idx, row in enumerate(rows, start=1):
            lvl = calc_level_fn(row["total_xp"])
            badge = get_badge_fn(lvl)
            display_name = f"@{row['username']}" if row["username"] else f"User {row['user_id']}"
            if idx <= 3:
                lines.append(
                    f"{medals[idx - 1]} <b>{esc(display_name)}</b> · {esc(badge)} <code>Lv.{lvl}</code> · <code>{row['total_xp']:,} XP</code>"
                )
            else:
                short_name = _truncate_name(display_name, 12)
                row_str = f"#{idx:<2} {short_name:<12} Lv.{lvl:<2} · {row['total_xp']:>6,}"
                row_lines.append(f"{ACCENT_DIAMOND} <code>{esc(row_str)}</code>")
        if row_lines:
            lines.append(SUB_DIVIDER)
            lines.extend(row_lines)

    lines.append(DIVIDER)
    if viewer_rank and viewer_rank > 0:
        lines.append(f"📍 <b>YOUR POSITION:</b> <code>#{viewer_rank}</code>")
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
