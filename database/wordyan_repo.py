"""
database/wordyan_repo.py
------------------------
Database queries for the Wordyan (word-guessing) game:
- Word dictionary CRUD
- Win/loss recording with separate Wordyan XP, scores, streaks, and 4L/5L/6L mode stats
- Wordyan-only profile, rank, and period/mode leaderboards
- Admin stat & XP adjustments for Wordyan
"""

import asyncio
from typing import List, Dict, Any, Optional, Tuple

from database.connection import run_with_db_retry
from game_settings import (
    WORDYAN_LEADERBOARD_TZ,
    WORDYAN_VALID_LENGTHS,
    calculate_wordyan_points,
)

_PERIOD_UNIT = {"daily": "day", "weekly": "week", "monthly": "month"}


# ==============================================================================
# WORD DICTIONARY MANAGEMENT
# ==============================================================================

async def get_all_words() -> List[Dict[str, Any]]:
    async def _op(pool):
        async with pool.acquire() as conn:
            rows = await conn.fetch("SELECT * FROM playword_words")
            return [dict(r) for r in rows]

    return await run_with_db_retry(_op)


async def check_word_exists(word: str) -> bool:
    clean_word = word.strip().lower()

    async def _op(pool):
        async with pool.acquire() as conn:
            val = await conn.fetchval("SELECT 1 FROM playword_words WHERE word = $1", clean_word)
            return bool(val)

    return await run_with_db_retry(_op)


async def add_word(word: str, length: int, can_guess: bool, can_target: bool, admin_id: int) -> bool:
    clean_word = word.strip().lower()

    async def _op(pool):
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO playword_words (word, word_length, is_guess_allowed, is_target_allowed, added_by)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (word) DO UPDATE
                SET is_guess_allowed = $3, is_target_allowed = $4;
                """,
                clean_word,
                length,
                can_guess,
                can_target,
                admin_id,
            )
            return True

    return await run_with_db_retry(_op)


async def remove_word(word: str) -> bool:
    clean_word = word.strip().lower()

    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute("DELETE FROM playword_words WHERE word = $1", clean_word)
            return res != "DELETE 0"

    return await run_with_db_retry(_op)


# ==============================================================================
# PLAYER RECORDING & STATS
# ==============================================================================

async def _upsert_wordyan_user(conn, user_id: int, first_name: Optional[str], username: Optional[str]) -> None:
    await conn.execute(
        """
        INSERT INTO playword_users (user_id, first_name, username)
        VALUES ($1, $2, $3)
        ON CONFLICT (user_id) DO UPDATE
        SET first_name = COALESCE($2, playword_users.first_name),
            username = COALESCE($3, playword_users.username);
        """,
        user_id,
        first_name,
        username,
    )


async def record_game_win(
    user_id: int,
    first_name: str,
    username: Optional[str],
    word: str,
    length: int,
    used: int,
    max_guesses: int,
    elapsed_seconds: float = 0.0,
    chat_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Saves a Wordyan win: updates per-length stats, playword_scores, and total_score (= 4L+5L+6L)."""
    points = calculate_wordyan_points(max_guesses, used, length)
    solve_sec = round(max(0.1, elapsed_seconds), 2)

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await _upsert_wordyan_user(conn, user_id, first_name, username)

                await conn.execute(
                    """
                    INSERT INTO playword_scores (user_id, word, word_length, attempts_used, points_awarded, chat_id, solve_time)
                    VALUES ($1, $2, $3, $4, $5, $6, $7);
                    """,
                    user_id,
                    word,
                    length,
                    used,
                    points,
                    chat_id,
                    solve_sec,
                )

                if length in WORDYAN_VALID_LENGTHS:
                    await conn.execute(
                        """
                        INSERT INTO playword_mode_stats (user_id, word_length, games, wins, points, best_points, attempts_sum)
                        VALUES ($1, $2, 1, 1, $3, $3, $4)
                        ON CONFLICT (user_id, word_length) DO UPDATE
                        SET games = playword_mode_stats.games + 1,
                            wins = playword_mode_stats.wins + 1,
                            points = playword_mode_stats.points + $3,
                            best_points = GREATEST(playword_mode_stats.best_points, $3),
                            attempts_sum = playword_mode_stats.attempts_sum + $4;
                        """,
                        user_id,
                        length,
                        points,
                        used,
                    )

                mode_total = await conn.fetchval(
                    """
                    SELECT COALESCE(SUM(points), 0)
                    FROM playword_mode_stats
                    WHERE user_id = $1 AND word_length = ANY($2::int[]);
                    """,
                    user_id,
                    list(WORDYAN_VALID_LENGTHS),
                )
                total_points = int(mode_total or 0)

                row = await conn.fetchrow(
                    """
                    UPDATE playword_users
                    SET total_games = total_games + 1,
                        games_won = games_won + 1,
                        total_score = $1,
                        xp = $1,
                        current_streak = current_streak + 1,
                        best_streak = GREATEST(best_streak, current_streak + 1),
                        fastest_time = CASE
                            WHEN fastest_time IS NULL THEN $3
                            ELSE LEAST(fastest_time, $3)
                        END
                    WHERE user_id = $2
                    RETURNING total_score, xp, current_streak, best_streak, fastest_time;
                    """,
                    total_points,
                    user_id,
                    solve_sec,
                )

        return {
            "points": points,
            "total_score": row["total_score"],
            "streak": row["current_streak"],
            "best_streak": row["best_streak"],
            "fastest_time": row["fastest_time"],
        }

    return await run_with_db_retry(_op)


async def record_game_loss(
    user_id: int,
    first_name: str,
    username: Optional[str],
    length: Optional[int] = None,
) -> int:
    """Saves a Wordyan loss, resets streak, and increments mode game count."""
    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await _upsert_wordyan_user(conn, user_id, first_name, username)
                await conn.execute(
                    """
                    UPDATE playword_users
                    SET total_games = total_games + 1,
                        current_streak = 0
                    WHERE user_id = $1;
                    """,
                    user_id,
                )
                if length in WORDYAN_VALID_LENGTHS:
                    await conn.execute(
                        """
                        INSERT INTO playword_mode_stats (user_id, word_length, games, wins, points, best_points, attempts_sum)
                        VALUES ($1, $2, 1, 0, 0, 0, 0)
                        ON CONFLICT (user_id, word_length) DO UPDATE
                        SET games = playword_mode_stats.games + 1;
                        """,
                        user_id,
                        length,
                    )
        return 0

    return await run_with_db_retry(_op)


async def get_wordyan_rank_stats(user_id: int) -> Dict[int | str, int]:
    """Lightweight query returning total_score and per-length (4L/5L/6L) points for rank checks."""
    async def _op(pool):
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                    COALESCE((SELECT total_score FROM playword_users WHERE user_id = $1), 0) AS total_score,
                    COALESCE(MAX(CASE WHEN word_length = 4 THEN points END), 0) AS p4,
                    COALESCE(MAX(CASE WHEN word_length = 5 THEN points END), 0) AS p5,
                    COALESCE(MAX(CASE WHEN word_length = 6 THEN points END), 0) AS p6
                FROM playword_mode_stats
                WHERE user_id = $1;
                """,
                user_id,
            )
        p4 = int(row["p4"] or 0) if row else 0
        p5 = int(row["p5"] or 0) if row else 0
        p6 = int(row["p6"] or 0) if row else 0
        mode_sum = p4 + p5 + p6
        total_score = int(row["total_score"] or 0) if row else 0
        return {
            "total": max(total_score, mode_sum) if mode_sum == 0 else mode_sum,
            4: p4,
            5: p5,
            6: p6,
        }

    return await run_with_db_retry(_op)


async def get_wordyan_profile(user_id: int) -> Optional[Dict[str, Any]]:
    """Returns a user's Wordyan-only profile and per-mode (4L/5L/6L) stats concurrently."""
    async def _op(pool):
        async def _fetch_user():
            async with pool.acquire() as conn:
                return await conn.fetchrow(
                    """
                    SELECT user_id, first_name, username, total_games, games_won, total_score,
                           COALESCE(xp, 0) AS xp, current_streak, best_streak, fastest_time,
                           COALESCE(wordyan_streak, 0) AS wordyan_streak,
                           COALESCE(wordyan_longest_streak, 0) AS wordyan_longest_streak
                    FROM playword_users WHERE user_id = $1;
                    """,
                    user_id,
                )

        async def _fetch_best():
            async with pool.acquire() as conn:
                return await conn.fetchval(
                    "SELECT MAX(points_awarded) FROM playword_scores WHERE user_id = $1;",
                    user_id,
                )

        async def _fetch_modes():
            async with pool.acquire() as conn:
                return await conn.fetch(
                    """
                    SELECT word_length, games, wins, points, best_points, attempts_sum
                    FROM playword_mode_stats WHERE user_id = $1;
                    """,
                    user_id,
                )

        row, best, mode_rows = await asyncio.gather(_fetch_user(), _fetch_best(), _fetch_modes())
        if not row:
            return None

        data = dict(row)
        data["best_score"] = best or 0
        modes = {
            n: {"games": 0, "wins": 0, "points": 0, "best_points": 0, "attempts_sum": 0}
            for n in WORDYAN_VALID_LENGTHS
        }
        for r in mode_rows:
            if r["word_length"] in modes:
                modes[r["word_length"]] = {
                    "games": r["games"],
                    "wins": r["wins"],
                    "points": r["points"],
                    "best_points": r["best_points"],
                    "attempts_sum": r["attempts_sum"],
                }
        data["modes"] = modes
        return data

    return await run_with_db_retry(_op)


# ==============================================================================
# WORDYAN LEADERBOARDS
# ==============================================================================

def _filters(period: str, length_filter: Optional[int], chat_id: Optional[int]) -> Tuple[str, list]:
    conditions: List[str] = []
    args: list = []

    unit = _PERIOD_UNIT.get(period)
    if unit:
        conditions.append(
            f"(s.created_at AT TIME ZONE '{WORDYAN_LEADERBOARD_TZ}') >= "
            f"date_trunc('{unit}', NOW() AT TIME ZONE '{WORDYAN_LEADERBOARD_TZ}')"
        )
    if length_filter in WORDYAN_VALID_LENGTHS:
        args.append(length_filter)
        conditions.append(f"s.word_length = ${len(args)}")
    if chat_id is not None:
        args.append(chat_id)
        conditions.append(f"s.chat_id = ${len(args)}")

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    return where_clause, args


async def get_wordyan_leaderboard(
    period: str,
    length_filter: Optional[int] = None,
    limit: int = 10,
    chat_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    where_clause, args = _filters(period, length_filter, chat_id)
    args.append(limit)

    query = f"""
        SELECT u.first_name, u.username, SUM(s.points_awarded) AS score, COUNT(s.id) AS wins
        FROM playword_scores s
        JOIN playword_users u ON s.user_id = u.user_id
        {where_clause}
        GROUP BY u.user_id, u.first_name, u.username
        ORDER BY score DESC
        LIMIT ${len(args)};
    """

    async def _op(pool):
        async with pool.acquire() as conn:
            rows = await conn.fetch(query, *args)
            return [dict(r) for r in rows]

    return await run_with_db_retry(_op)


async def get_wordyan_global_rank(user_id: int) -> int:
    async def _op(pool):
        async with pool.acquire() as conn:
            rank = await conn.fetchval(
                """
                SELECT COUNT(*) + 1 FROM playword_users
                WHERE total_score > COALESCE((SELECT total_score FROM playword_users WHERE user_id = $1), 0);
                """,
                user_id,
            )
            return int(rank or 1)

    return await run_with_db_retry(_op)


# ==============================================================================
# ADMIN STAT & XP CONTROLS FOR WORDYAN
# ==============================================================================

async def _fetch_wordyan_mode_summary(conn, user_id: int) -> Dict[int | str, int]:
    rows = await conn.fetch(
        """
        SELECT word_length, games, wins, points
        FROM playword_mode_stats
        WHERE user_id = $1 AND word_length = ANY($2::int[]);
        """,
        user_id,
        list(WORDYAN_VALID_LENGTHS),
    )
    pts = {n: 0 for n in WORDYAN_VALID_LENGTHS}
    wins = {n: 0 for n in WORDYAN_VALID_LENGTHS}
    games = {n: 0 for n in WORDYAN_VALID_LENGTHS}
    for r in rows:
        wl = int(r["word_length"])
        if wl in pts:
            pts[wl] = int(r["points"] or 0)
            wins[wl] = int(r["wins"] or 0)
            games[wl] = int(r["games"] or 0)
    total_pts = sum(pts.values())
    total_wins = sum(wins.values())
    total_games = sum(games.values())
    return {
        "total": total_pts,
        4: pts[4],
        5: pts[5],
        6: pts[6],
        "w4": wins[4],
        "w5": wins[5],
        "w6": wins[6],
        "wins": total_wins,
        "games": total_games,
    }


async def adjust_wordyan_mode_points(
    user_id: int,
    lengths: Tuple[int, ...] | List[int],
    value: int,
    mode: str = "set",
    first_name: Optional[str] = None,
    username: Optional[str] = None,
) -> Dict[int | str, int]:
    """Sets or adds points on 4L/5L/6L modes and syncs total_score = xp = 4L+5L+6L."""
    valid_lengths = [wl for wl in lengths if wl in WORDYAN_VALID_LENGTHS] or list(WORDYAN_VALID_LENGTHS)

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await _upsert_wordyan_user(conn, user_id, first_name, username)
                for wl in valid_lengths:
                    if mode == "set":
                        pts_val = max(0, value)
                        await conn.execute(
                            """
                            INSERT INTO playword_mode_stats (user_id, word_length, points)
                            VALUES ($1, $2, $3)
                            ON CONFLICT (user_id, word_length) DO UPDATE
                            SET points = $3;
                            """,
                            user_id,
                            wl,
                            pts_val,
                        )
                    else:
                        await conn.execute(
                            """
                            INSERT INTO playword_mode_stats (user_id, word_length, points)
                            VALUES ($1, $2, GREATEST(0, $3))
                            ON CONFLICT (user_id, word_length) DO UPDATE
                            SET points = GREATEST(0, playword_mode_stats.points + $3);
                            """,
                            user_id,
                            wl,
                            value,
                        )

                summary = await _fetch_wordyan_mode_summary(conn, user_id)
                await conn.execute(
                    """
                    UPDATE playword_users
                    SET total_score = $1,
                        xp = $1
                    WHERE user_id = $2;
                    """,
                    summary["total"],
                    user_id,
                )
        return summary

    return await run_with_db_retry(_op)


async def set_wordyan_xp(user_id: int, xp: int) -> bool:
    await adjust_wordyan_mode_points(user_id, WORDYAN_VALID_LENGTHS, xp, mode="set")
    return True


async def add_wordyan_xp(user_id: int, delta: int) -> bool:
    await adjust_wordyan_mode_points(user_id, WORDYAN_VALID_LENGTHS, delta, mode="add")
    return True


async def reset_wordyan_stats(user_id: int) -> bool:
    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                res = await conn.execute(
                    """
                    UPDATE playword_users
                    SET total_games = 0, games_won = 0, total_score = 0,
                        current_streak = 0, best_streak = 0, xp = 0
                    WHERE user_id = $1;
                    """,
                    user_id,
                )
                await conn.execute("DELETE FROM playword_scores WHERE user_id = $1", user_id)
                await conn.execute("DELETE FROM playword_mode_stats WHERE user_id = $1", user_id)
            return res != "UPDATE 0"

    return await run_with_db_retry(_op)


async def reset_wordyan_mode_stats(
    user_id: int,
    lengths: Tuple[int, ...] | List[int],
) -> Dict[int | str, int]:
    """Resets specific Wordyan length stats (4L/5L/6L) and recomputes user totals."""
    valid_lengths = [wl for wl in lengths if wl in WORDYAN_VALID_LENGTHS]

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                if valid_lengths:
                    await conn.execute(
                        "DELETE FROM playword_scores WHERE user_id = $1 AND word_length = ANY($2::int[])",
                        user_id,
                        valid_lengths,
                    )
                    await conn.execute(
                        "DELETE FROM playword_mode_stats WHERE user_id = $1 AND word_length = ANY($2::int[])",
                        user_id,
                        valid_lengths,
                    )
                summary = await _fetch_wordyan_mode_summary(conn, user_id)
                await conn.execute(
                    """
                    UPDATE playword_users
                    SET total_score = $1,
                        xp = $1,
                        games_won = $2,
                        total_games = $3
                    WHERE user_id = $4;
                    """,
                    summary["total"],
                    summary["wins"],
                    summary["games"],
                    user_id,
                )
        return summary

    return await run_with_db_retry(_op)


async def set_wordyan_mode_full_stats(
    user_id: int,
    mode_updates: Dict[int, Tuple[int, int, Optional[int]]],
    first_name: Optional[str] = None,
    username: Optional[str] = None,
) -> Dict[int | str, int]:
    """Restores 4L/5L/6L points and wins (and optional games) and syncs user totals."""
    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await _upsert_wordyan_user(conn, user_id, first_name, username)
                for wl, (pts, wins, games) in mode_updates.items():
                    if wl not in WORDYAN_VALID_LENGTHS:
                        continue
                    clean_pts = max(0, pts)
                    clean_wins = max(0, wins)
                    if games is None:
                        await conn.execute(
                            """
                            INSERT INTO playword_mode_stats (user_id, word_length, games, wins, points)
                            VALUES ($1, $2, $3, $3, $4)
                            ON CONFLICT (user_id, word_length) DO UPDATE
                            SET points = $4,
                                wins = $3,
                                games = GREATEST(playword_mode_stats.games, $3);
                            """,
                            user_id,
                            wl,
                            clean_wins,
                            clean_pts,
                        )
                    else:
                        clean_games = max(clean_wins, max(0, games))
                        await conn.execute(
                            """
                            INSERT INTO playword_mode_stats (user_id, word_length, games, wins, points)
                            VALUES ($1, $2, $3, $4, $5)
                            ON CONFLICT (user_id, word_length) DO UPDATE
                            SET games = $3,
                                wins = $4,
                                points = $5;
                            """,
                            user_id,
                            wl,
                            clean_games,
                            clean_wins,
                            clean_pts,
                        )

                summary = await _fetch_wordyan_mode_summary(conn, user_id)
                has_explicit_games = any(g is not None for _, _, g in mode_updates.values())
                if has_explicit_games:
                    await conn.execute(
                        """
                        UPDATE playword_users
                        SET total_score = $1,
                            xp = $1,
                            games_won = $2,
                            total_games = GREATEST($3, $2)
                        WHERE user_id = $4;
                        """,
                        summary["total"],
                        summary["wins"],
                        summary["games"],
                        user_id,
                    )
                else:
                    await conn.execute(
                        """
                        UPDATE playword_users
                        SET total_score = $1,
                            xp = $1,
                            games_won = $2,
                            total_games = GREATEST(total_games, $3)
                        WHERE user_id = $4;
                        """,
                        summary["total"],
                        summary["wins"],
                        summary["games"],
                        user_id,
                    )
        return summary

    return await run_with_db_retry(_op)


async def update_wordyan_single_stat(
    user_id: int,
    stat_key: str,
    value: int,
    first_name: Optional[str] = None,
    username: Optional[str] = None,
) -> Dict[int | str, int]:
    """
    Updates a single Wordyan stat ('p4', 'w4', 'p5', 'w5', 'p6', 'w6', or 'wgames')
    and recalculates total_score = xp = 4L+5L+6L and games_won = 4L_wins+5L_wins+6L_wins.
    """
    clean_val = max(0, value)

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await _upsert_wordyan_user(conn, user_id, first_name, username)

                if stat_key in ("p4", "p5", "p6"):
                    wl = int(stat_key[1])
                    await conn.execute(
                        """
                        INSERT INTO playword_mode_stats (user_id, word_length, points)
                        VALUES ($1, $2, $3)
                        ON CONFLICT (user_id, word_length) DO UPDATE
                        SET points = $3;
                        """,
                        user_id,
                        wl,
                        clean_val,
                    )
                elif stat_key in ("w4", "w5", "w6"):
                    wl = int(stat_key[1])
                    await conn.execute(
                        """
                        INSERT INTO playword_mode_stats (user_id, word_length, games, wins)
                        VALUES ($1, $2, $3, $3)
                        ON CONFLICT (user_id, word_length) DO UPDATE
                        SET wins = $3,
                            games = GREATEST(playword_mode_stats.games, $3);
                        """,
                        user_id,
                        wl,
                        clean_val,
                    )

                summary = await _fetch_wordyan_mode_summary(conn, user_id)
                if stat_key == "wgames":
                    await conn.execute(
                        """
                        UPDATE playword_users
                        SET total_games = $1,
                            total_score = $2,
                            xp = $2,
                            games_won = $3
                        WHERE user_id = $4;
                        """,
                        clean_val,
                        summary["total"],
                        summary["wins"],
                        user_id,
                    )
                    summary["total_games"] = clean_val
                else:
                    row = await conn.fetchrow(
                        """
                        UPDATE playword_users
                        SET total_score = $1,
                            xp = $1,
                            games_won = $2,
                            total_games = GREATEST(total_games, $2)
                        WHERE user_id = $3
                        RETURNING total_games;
                        """,
                        summary["total"],
                        summary["wins"],
                        user_id,
                    )
                    summary["total_games"] = int(row["total_games"] or 0) if row else summary["games"]
        return summary

    return await run_with_db_retry(_op)


async def set_wordyan_full_stats(user_id: int, xp: int, score: int, games: int, wins: int) -> bool:
    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute(
                """
                INSERT INTO playword_users (user_id, xp, total_score, total_games, games_won)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (user_id) DO UPDATE
                SET xp = $2, total_score = $3, total_games = $4, games_won = $5;
                """,
                user_id,
                max(0, xp),
                max(0, score),
                max(0, games),
                max(0, wins),
            )
            return bool(res)

    return await run_with_db_retry(_op)


async def award_wordyan_clue_assist(
    user_id: int,
    first_name: Optional[str],
    username: Optional[str],
    length: int,
    assist_xp: int,
) -> None:
    """Awards end-of-match Clue Assist XP (without incrementing wins/games)."""
    xp_add = max(0, min(5, int(assist_xp)))
    if xp_add <= 0:
        return

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await _upsert_wordyan_user(conn, user_id, first_name, username)
                if length in WORDYAN_VALID_LENGTHS:
                    await conn.execute(
                        """
                        INSERT INTO playword_mode_stats (user_id, word_length, games, wins, points, best_points, attempts_sum)
                        VALUES ($1, $2, 0, 0, $3, 0, 0)
                        ON CONFLICT (user_id, word_length) DO UPDATE
                        SET points = playword_mode_stats.points + $3;
                        """,
                        user_id,
                        length,
                        xp_add,
                    )
                mode_total = await conn.fetchval(
                    """
                    SELECT COALESCE(SUM(points), 0)
                    FROM playword_mode_stats
                    WHERE user_id = $1 AND word_length = ANY($2::int[]);
                    """,
                    user_id,
                    list(WORDYAN_VALID_LENGTHS),
                )
                total_points = int(mode_total or 0)
                await conn.execute(
                    """
                    UPDATE playword_users
                    SET total_score = GREATEST(total_score + $1, $2),
                        xp = GREATEST(xp + $1, $2)
                    WHERE user_id = $3;
                    """,
                    xp_add,
                    total_points,
                    user_id,
                )

    await run_with_db_retry(_op)
