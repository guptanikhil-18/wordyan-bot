"""
database/abacus_repo.py
-----------------------
Database queries for the Abacus (speed math) game:
- Player creation, XP & solve recording, Battle Royale match/win tracking
- Abacus-only leaderboard & global rank
- Admin stat & XP recovery controls for Abacus
"""

from typing import Optional, Dict, Any, List
from database.connection import run_with_db_retry


async def _get_or_create_player_conn(conn, user_id: int, username: Optional[str]) -> Dict[str, Any]:
    clean_username = username if username else f"User_{user_id}"
    row = await conn.fetchrow("SELECT * FROM abacus_players WHERE user_id = $1", user_id)
    if row:
        if username and row["username"] != username:
            await conn.execute("UPDATE abacus_players SET username = $1 WHERE user_id = $2", username, user_id)
        return dict(row)

    await conn.execute(
        """
        INSERT INTO abacus_players (user_id, username, total_xp, correct_answers, mp_played, mp_wins)
        VALUES ($1, $2, 0, 0, 0, 0)
        ON CONFLICT (user_id) DO NOTHING;
        """,
        user_id,
        clean_username,
    )
    return {
        "user_id": user_id,
        "username": clean_username,
        "total_xp": 0,
        "correct_answers": 0,
        "mp_played": 0,
        "mp_wins": 0,
        "full_clears": 0,
    }


async def get_or_create_player(user_id: int, username: Optional[str]) -> Dict[str, Any]:
    async def _op(pool):
        async with pool.acquire() as conn:
            return await _get_or_create_player_conn(conn, user_id, username)

    return await run_with_db_retry(_op)


async def get_abacus_player(user_id: int) -> Optional[Dict[str, Any]]:
    async def _op(pool):
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM abacus_players WHERE user_id = $1", user_id)
            return dict(row) if row else None

    return await run_with_db_retry(_op)


async def record_correct_answer(user_id: int, username: Optional[str], xp_gained: int) -> Dict[str, Any]:
    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                player = await _get_or_create_player_conn(conn, user_id, username)
                new_xp = player["total_xp"] + xp_gained
                new_correct = player["correct_answers"] + 1
                await conn.execute(
                    """
                    UPDATE abacus_players
                    SET total_xp = $1, correct_answers = $2, username = $3
                    WHERE user_id = $4;
                    """,
                    new_xp,
                    new_correct,
                    username or player["username"],
                    user_id,
                )
                player["total_xp"] = new_xp
                player["correct_answers"] = new_correct
                return player

    return await run_with_db_retry(_op)


async def record_mp_match_played(user_id: int, username: Optional[str]) -> None:
    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                player = await _get_or_create_player_conn(conn, user_id, username)
                await conn.execute(
                    "UPDATE abacus_players SET mp_played = mp_played + 1, username = $1 WHERE user_id = $2",
                    username or player["username"],
                    user_id,
                )

    await run_with_db_retry(_op)


async def record_mp_match_win(user_id: int, username: Optional[str]) -> None:
    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                player = await _get_or_create_player_conn(conn, user_id, username)
                await conn.execute(
                    "UPDATE abacus_players SET mp_wins = mp_wins + 1, username = $1 WHERE user_id = $2",
                    username or player["username"],
                    user_id,
                )

    await run_with_db_retry(_op)


async def increment_abacus_full_clear(user_id: int, username: Optional[str]) -> int:
    """Increments 1->30 full gauntlet clears and returns the updated count."""
    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                player = await _get_or_create_player_conn(conn, user_id, username)
                new_clears = await conn.fetchval(
                    """
                    UPDATE abacus_players
                    SET full_clears = COALESCE(full_clears, 0) + 1,
                        username = $1
                    WHERE user_id = $2
                    RETURNING full_clears;
                    """,
                    username or player["username"],
                    user_id,
                )
                return int(new_clears or 1)

    return await run_with_db_retry(_op)


async def get_abacus_leaderboard(limit: int = 10) -> List[Dict[str, Any]]:
    async def _op(pool):
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT user_id, username, total_xp, correct_answers, mp_played, mp_wins
                FROM abacus_players
                ORDER BY total_xp DESC
                LIMIT $1;
                """,
                limit,
            )
            return [dict(r) for r in rows]

    return await run_with_db_retry(_op)


async def get_abacus_rank(user_id: int) -> int:
    async def _op(pool):
        async with pool.acquire() as conn:
            rank = await conn.fetchval(
                """
                SELECT COUNT(*) + 1
                FROM abacus_players
                WHERE total_xp > (SELECT COALESCE(total_xp, 0) FROM abacus_players WHERE user_id = $1);
                """,
                user_id,
            )
            return int(rank or 1)

    return await run_with_db_retry(_op)


# ==============================================================================
# ADMIN STAT & XP CONTROLS FOR ABACUS
# ==============================================================================

async def set_abacus_xp(user_id: int, new_xp: int) -> bool:
    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute(
                "UPDATE abacus_players SET total_xp = $1 WHERE user_id = $2",
                max(0, new_xp),
                user_id,
            )
            return res != "UPDATE 0"

    return await run_with_db_retry(_op)


async def add_abacus_xp(user_id: int, delta: int) -> bool:
    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute(
                "UPDATE abacus_players SET total_xp = GREATEST(0, total_xp + $1) WHERE user_id = $2",
                delta,
                user_id,
            )
            return res != "UPDATE 0"

    return await run_with_db_retry(_op)


async def reset_abacus_stats(user_id: int) -> bool:
    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute(
                """
                UPDATE abacus_players
                SET total_xp = 0, correct_answers = 0, mp_played = 0, mp_wins = 0, full_clears = 0
                WHERE user_id = $1;
                """,
                user_id,
            )
            return res != "UPDATE 0"

    return await run_with_db_retry(_op)


_ABACUS_STAT_COLUMNS = {
    "axp": "total_xp",
    "asolves": "correct_answers",
    "aplayed": "mp_played",
    "awins": "mp_wins",
}


async def update_abacus_single_stat(
    user_id: int,
    stat_key: str,
    value: int,
    username: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    col = _ABACUS_STAT_COLUMNS.get(stat_key)
    if not col:
        return None

    clean_val = max(0, value)
    clean_username = username if username else f"User_{user_id}"

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO abacus_players (user_id, username, total_xp, correct_answers, mp_played, mp_wins)
                    VALUES ($1, $2, 0, 0, 0, 0)
                    ON CONFLICT (user_id) DO NOTHING;
                    """,
                    user_id,
                    clean_username,
                )
                row = await conn.fetchrow(
                    f"UPDATE abacus_players SET {col} = $1 WHERE user_id = $2 RETURNING *;",
                    clean_val,
                    user_id,
                )
                return dict(row) if row else None

    return await run_with_db_retry(_op)


async def set_abacus_full_stats(user_id: int, xp: int, solves: int, played: int, wins: int) -> bool:
    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute(
                """
                INSERT INTO abacus_players (user_id, total_xp, correct_answers, mp_played, mp_wins)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (user_id) DO UPDATE
                SET total_xp = $2, correct_answers = $3, mp_played = $4, mp_wins = $5;
                """,
                user_id,
                max(0, xp),
                max(0, solves),
                max(0, played),
                max(0, wins),
            )
            return bool(res)

    return await run_with_db_retry(_op)
