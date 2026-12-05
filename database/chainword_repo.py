"""
database/chainword_repo.py
--------------------------
Standalone PostgreSQL queries for ChainWord (/chainstats and /setchainstats).
Completely isolated from Wordyan and Abacus stats/profiles/leaderboards.
"""

from typing import Any, Dict, Iterable, List, Optional, Set
from database.connection import run_with_db_retry

MODE_COLUMNS: Dict[str, tuple[str, str]] = {
    "classic": ("classic_played", "classic_wins"),
    "elimination": ("elim_played", "elim_wins"),
    "banned": ("banned_played", "banned_wins"),
    "required": ("required_played", "required_wins"),
    "chaos": ("chaos_played", "chaos_wins"),
}

CHAINWORD_STAT_COLUMNS: Dict[str, str] = {
    "classic_played": "classic_played",
    "classic_wins": "classic_wins",
    "elim_played": "elim_played",
    "elim_wins": "elim_wins",
    "banned_played": "banned_played",
    "banned_wins": "banned_wins",
    "required_played": "required_played",
    "required_wins": "required_wins",
    "chaos_played": "chaos_played",
    "chaos_wins": "chaos_wins",
    "words_played": "words_played",
    "longest_word": "longest_word",
}


async def get_chainword_stats(user_id: int) -> Optional[Dict[str, Any]]:
    """Fetches a player's ChainWord stats row, or None if they haven't played yet."""
    async def _op(pool):
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM chainword_stats WHERE user_id = $1;",
                user_id,
            )
            return dict(row) if row else None

    return await run_with_db_retry(_op)


async def record_chainword_match_results(
    mode: str,
    participants: Iterable[Dict[str, Any]],
    winner_ids: Set[int],
) -> None:
    """
    Atomically persists match played, wins, valid words played, and longest word
    for every participant at the end of a ChainWord match.
    """
    cols = MODE_COLUMNS.get(mode)
    if not cols:
        return
    played_col, wins_col = cols

    rows: List[Dict[str, Any]] = list(participants)
    if not rows:
        return

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                for p in rows:
                    uid = int(p["user_id"])
                    username = p.get("username")
                    first_name = p.get("first_name")
                    words_played = int(p.get("words_played", 0))
                    longest_word = str(p.get("longest_word", "") or "").upper()
                    won = 1 if uid in winner_ids else 0

                    await conn.execute(
                        f"""
                        INSERT INTO chainword_stats (
                            user_id, username, first_name,
                            {played_col}, {wins_col},
                            words_played, longest_word
                        )
                        VALUES ($1, $2, $3, 1, $4, $5, $6)
                        ON CONFLICT (user_id) DO UPDATE
                        SET username = COALESCE($2, chainword_stats.username),
                            first_name = COALESCE($3, chainword_stats.first_name),
                            {played_col} = chainword_stats.{played_col} + 1,
                            {wins_col} = chainword_stats.{wins_col} + $4,
                            words_played = chainword_stats.words_played + $5,
                            longest_word = CASE
                                WHEN LENGTH($6) > LENGTH(COALESCE(chainword_stats.longest_word, ''))
                                    THEN $6
                                ELSE COALESCE(chainword_stats.longest_word, '')
                            END;
                        """,
                        uid,
                        username,
                        first_name,
                        won,
                        words_played,
                        longest_word,
                    )

    await run_with_db_retry(_op)


async def update_chainword_single_stat(
    user_id: int,
    stat_key: str,
    value: Any,
    first_name: Optional[str] = None,
    username: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Updates a single ChainWord stat column (creating the player row if missing)."""
    col = CHAINWORD_STAT_COLUMNS.get(stat_key)
    if not col:
        return None

    clean_val: Any = str(value or "").strip().upper() if col == "longest_word" else max(0, int(value))

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO chainword_stats (user_id, username, first_name)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (user_id) DO UPDATE
                    SET username = COALESCE($2, chainword_stats.username),
                        first_name = COALESCE($3, chainword_stats.first_name);
                    """,
                    user_id,
                    username,
                    first_name,
                )
                row = await conn.fetchrow(
                    f"UPDATE chainword_stats SET {col} = $1 WHERE user_id = $2 RETURNING *;",
                    clean_val,
                    user_id,
                )
                return dict(row) if row else None

    return await run_with_db_retry(_op)


async def set_chainword_full_stats(
    user_id: int,
    values: Dict[str, Any],
    first_name: Optional[str] = None,
    username: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Atomically sets all 12 ChainWord stat fields for a player."""
    cp = max(0, int(values.get("classic_played", 0)))
    cw = max(0, int(values.get("classic_wins", 0)))
    ep = max(0, int(values.get("elim_played", 0)))
    ew = max(0, int(values.get("elim_wins", 0)))
    bp = max(0, int(values.get("banned_played", 0)))
    bw = max(0, int(values.get("banned_wins", 0)))
    rp = max(0, int(values.get("required_played", 0)))
    rw = max(0, int(values.get("required_wins", 0)))
    xp = max(0, int(values.get("chaos_played", 0)))
    xw = max(0, int(values.get("chaos_wins", 0)))
    wp = max(0, int(values.get("words_played", 0)))
    lw = str(values.get("longest_word", "") or "").strip().upper()

    async def _op(pool):
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO chainword_stats (
                    user_id, username, first_name,
                    classic_played, classic_wins,
                    elim_played, elim_wins,
                    banned_played, banned_wins,
                    required_played, required_wins,
                    chaos_played, chaos_wins,
                    words_played, longest_word
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
                ON CONFLICT (user_id) DO UPDATE
                SET username = COALESCE($2, chainword_stats.username),
                    first_name = COALESCE($3, chainword_stats.first_name),
                    classic_played = $4,
                    classic_wins = $5,
                    elim_played = $6,
                    elim_wins = $7,
                    banned_played = $8,
                    banned_wins = $9,
                    required_played = $10,
                    required_wins = $11,
                    chaos_played = $12,
                    chaos_wins = $13,
                    words_played = $14,
                    longest_word = $15
                RETURNING *;
                """,
                user_id,
                username,
                first_name,
                cp, cw,
                ep, ew,
                bp, bw,
                rp, rw,
                xp, xw,
                wp, lw,
            )
            return dict(row) if row else None

    return await run_with_db_retry(_op)


async def reset_chainword_stats(user_id: int) -> bool:
    """Resets all ChainWord stats for a player to zero / empty string."""
    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute(
                """
                UPDATE chainword_stats
                SET classic_played = 0, classic_wins = 0,
                    elim_played = 0, elim_wins = 0,
                    banned_played = 0, banned_wins = 0,
                    required_played = 0, required_wins = 0,
                    chaos_played = 0, chaos_wins = 0,
                    words_played = 0, longest_word = ''
                WHERE user_id = $1;
                """,
                user_id,
            )
            return res != "UPDATE 0"

    return await run_with_db_retry(_op)
