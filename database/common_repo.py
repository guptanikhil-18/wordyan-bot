"""
database/common_repo.py
-----------------------
Shared database operations for the unified WORDYAN bot:
- User identity & ban/unban system (blocks all games)
- Owner / sub-admin checks
- Persistent maintenance mode toggle
- Chat registration for /broadcast
- Combined /botstats & target user resolution
"""

from datetime import date, datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
from zoneinfo import ZoneInfo
from config import ADMIN_IDS
from database.connection import run_with_db_retry

_IST_TZ = ZoneInfo("Asia/Kolkata")


# ==============================================================================
# USER IDENTITY & UNIFIED BAN SYSTEM
# ==============================================================================

async def upsert_bot_user(user_id: int, first_name: Optional[str], username: Optional[str]) -> bool:
    """Keeps bot_users updated with latest identity; returns True if newly inserted."""
    async def _op(pool):
        async with pool.acquire() as conn:
            is_new = await conn.fetchval(
                """
                INSERT INTO bot_users (user_id, first_name, username)
                VALUES ($1, $2, $3)
                ON CONFLICT (user_id) DO UPDATE
                SET first_name = COALESCE($2, bot_users.first_name),
                    username = COALESCE($3, bot_users.username)
                RETURNING (xmax = 0);
                """,
                user_id,
                first_name,
                username,
            )
            return bool(is_new)

    return await run_with_db_retry(_op)


async def is_user_banned(user_id: int) -> bool:
    """Returns True if the user is banned from WORDYAN. Owners are never banned."""
    if user_id in ADMIN_IDS:
        return False

    async def _op(pool):
        async with pool.acquire() as conn:
            val = await conn.fetchval(
                "SELECT is_banned FROM bot_users WHERE user_id = $1",
                user_id,
            )
            return bool(val)

    return await run_with_db_retry(_op)


async def set_user_ban(
    user_id: int,
    banned: bool,
    first_name: Optional[str] = None,
    username: Optional[str] = None,
) -> None:
    """Bans or unbans a user across all games."""
    async def _op(pool):
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO bot_users (user_id, first_name, username, is_banned)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT (user_id) DO UPDATE
                SET is_banned = $4,
                    first_name = COALESCE($2, bot_users.first_name),
                    username = COALESCE($3, bot_users.username);
                """,
                user_id,
                first_name,
                username,
                banned,
            )

    await run_with_db_retry(_op)


async def get_banned_users(limit: int = 8, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
    """Returns (banned_user_rows, total_banned_count) ordered by user_id."""
    async def _op(pool):
        async with pool.acquire() as conn:
            total = await conn.fetchval(
                "SELECT COUNT(*) FROM bot_users WHERE is_banned = TRUE"
            )
            rows = await conn.fetch(
                """
                SELECT user_id, first_name, username, created_at
                FROM bot_users
                WHERE is_banned = TRUE
                ORDER BY created_at DESC NULLS LAST, user_id ASC
                LIMIT $1 OFFSET $2
                """,
                limit,
                offset,
            )
            return [dict(r) for r in rows], int(total or 0)

    return await run_with_db_retry(_op)


async def find_user_by_target(target: str) -> Optional[Dict[str, Any]]:
    """
    Looks up a user across bot_users, playword_users, abacus_players, and chainword_stats
    by numeric user_id or @username.
    """
    clean = target.replace("@", "").strip()

    async def _op(pool):
        async with pool.acquire() as conn:
            if clean.isdigit():
                uid = int(clean)
                for table in ("bot_users", "playword_users", "abacus_players", "chainword_stats"):
                    row = await conn.fetchrow(f"SELECT * FROM {table} WHERE user_id = $1", uid)
                    if row:
                        return dict(row)
                return None

            for table in ("bot_users", "playword_users", "abacus_players", "chainword_stats"):
                row = await conn.fetchrow(
                    f"SELECT * FROM {table} WHERE LOWER(username) = LOWER($1)",
                    clean,
                )
                if row:
                    return dict(row)
            return None

    return await run_with_db_retry(_op)


# ==============================================================================
# ADMIN & OWNER PERMISSIONS
# ==============================================================================

def is_owner(user_id: int) -> bool:
    """Checks if user_id is listed in ADMIN_IDS from .env."""
    return user_id in ADMIN_IDS


async def is_admin_or_owner(user_id: int) -> bool:
    """Checks if user_id is a .env Owner or a database Sub-Admin."""
    if user_id in ADMIN_IDS:
        return True

    async def _op(pool):
        async with pool.acquire() as conn:
            val = await conn.fetchval("SELECT 1 FROM bot_admins WHERE user_id = $1", user_id)
            return bool(val)

    return await run_with_db_retry(_op)


async def add_bot_admin(user_id: int, username: Optional[str], added_by: int) -> bool:
    clean_uname = username.replace("@", "") if username else None

    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute(
                """
                INSERT INTO bot_admins (user_id, username, added_by)
                VALUES ($1, $2, $3)
                ON CONFLICT (user_id) DO NOTHING;
                """,
                user_id,
                clean_uname,
                added_by,
            )
            return "INSERT 0 1" in res

    return await run_with_db_retry(_op)


async def remove_bot_admin(user_id: int) -> bool:
    async def _op(pool):
        async with pool.acquire() as conn:
            res = await conn.execute("DELETE FROM bot_admins WHERE user_id = $1", user_id)
            return res != "DELETE 0"

    return await run_with_db_retry(_op)


async def get_all_admins() -> List[Dict[str, Any]]:
    async def _op(pool):
        async with pool.acquire() as conn:
            rows = await conn.fetch("SELECT user_id, username, added_by FROM bot_admins ORDER BY user_id")
            return [dict(r) for r in rows]

    return await run_with_db_retry(_op)


# ==============================================================================
# MAINTENANCE MODE (Persisted in bot_settings)
# ==============================================================================

async def get_maintenance_mode() -> bool:
    async def _op(pool):
        async with pool.acquire() as conn:
            val = await conn.fetchval("SELECT value FROM bot_settings WHERE key = 'maintenance_mode'")
            return val == "true"

    return await run_with_db_retry(_op)


async def set_maintenance_mode(enabled: bool) -> None:
    async def _op(pool):
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO bot_settings (key, value)
                VALUES ('maintenance_mode', $1)
                ON CONFLICT (key) DO UPDATE SET value = $1;
                """,
                "true" if enabled else "false",
            )

    await run_with_db_retry(_op)


# ==============================================================================
# CHAT TRACKING & BROADCASTING
# ==============================================================================

async def register_chat(
    chat_id: int,
    chat_type: str,
    title: Optional[str] = None,
    username: Optional[str] = None,
) -> None:
    async def _op(pool):
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO bot_chats (chat_id, chat_type, title, username, is_active, updated_at)
                VALUES ($1, $2, $3, $4, TRUE, CURRENT_TIMESTAMP)
                ON CONFLICT (chat_id) DO UPDATE
                SET chat_type = $2,
                    title = COALESCE($3, bot_chats.title),
                    username = COALESCE($4, bot_chats.username),
                    is_active = TRUE,
                    updated_at = CURRENT_TIMESTAMP;
                """,
                chat_id,
                chat_type,
                title,
                username,
            )

    await run_with_db_retry(_op)


async def unregister_chat(chat_id: int) -> None:
    """Marks a chat as inactive instead of deleting history so /groups tracks active/inactive arenas."""
    async def _op(pool):
        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE bot_chats
                SET is_active = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE chat_id = $1;
                """,
                chat_id,
            )

    await run_with_db_retry(_op)


async def get_all_broadcast_chats() -> List[int]:
    async def _op(pool):
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT chat_id FROM bot_chats WHERE COALESCE(is_active, TRUE) = TRUE;"
            )
            return [r["chat_id"] for r in rows]

    return await run_with_db_retry(_op)


async def get_registered_groups() -> List[Dict[str, Any]]:
    """Returns all registered group/supergroup arenas ordered by active status and recent activity."""
    async def _op(pool):
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT
                    chat_id,
                    chat_type,
                    title,
                    username,
                    COALESCE(is_active, TRUE) AS is_active,
                    created_at,
                    updated_at
                FROM bot_chats
                WHERE chat_id < 0 OR chat_type IN ('group', 'supergroup')
                ORDER BY COALESCE(is_active, TRUE) DESC,
                         updated_at DESC NULLS LAST,
                         created_at DESC;
                """
            )
            return [dict(r) for r in rows]

    return await run_with_db_retry(_op)


async def next_admin_audit_seq() -> int:
    """Atomically increments and returns the sequential admin audit report number."""
    async def _op(pool):
        async with pool.acquire() as conn:
            val = await conn.fetchval(
                """
                INSERT INTO bot_settings (key, value)
                VALUES ('admin_audit_seq', '1')
                ON CONFLICT (key) DO UPDATE
                SET value = (
                    CASE
                        WHEN bot_settings.value ~ '^[0-9]+$' THEN (bot_settings.value::bigint + 1)
                        ELSE 1
                    END
                )::text
                RETURNING value::bigint;
                """
            )
            return int(val or 1)

    return await run_with_db_retry(_op)


# ==============================================================================
# UNIFIED SYSTEM METRICS (/botstats)
# ==============================================================================

async def get_bot_metrics() -> Dict[str, int]:
    async def _op(pool):
        async with pool.acquire() as conn:
            total_users = await conn.fetchval("SELECT COUNT(*) FROM bot_users")
            banned_users = await conn.fetchval("SELECT COUNT(*) FROM bot_users WHERE is_banned = TRUE")
            total_chats = await conn.fetchval("SELECT COUNT(*) FROM bot_chats")

            wordyan_players = await conn.fetchval("SELECT COUNT(*) FROM playword_users")
            wordyan_games = await conn.fetchval("SELECT COALESCE(SUM(total_games), 0) FROM playword_users")
            wordyan_words = await conn.fetchval("SELECT COUNT(*) FROM playword_words")

            abacus_players = await conn.fetchval("SELECT COUNT(*) FROM abacus_players")
            abacus_solves = await conn.fetchval("SELECT COALESCE(SUM(correct_answers), 0) FROM abacus_players")
            abacus_mp = await conn.fetchval("SELECT COALESCE(SUM(mp_played), 0) FROM abacus_players")

            return {
            "total_users": int(total_users or 0),
            "banned_users": int(banned_users or 0),
            "total_chats": int(total_chats or 0),
            "wordyan_players": int(wordyan_players or 0),
            "wordyan_games": int(wordyan_games or 0),
            "wordyan_words": int(wordyan_words or 0),
            "abacus_players": int(abacus_players or 0),
            "abacus_solves": int(abacus_solves or 0),
            "abacus_mp": int(abacus_mp or 0),
        }

    return await run_with_db_retry(_op)


# ==============================================================================
# ATOMIC STAT TRANSFER (/transferstats <old_uid> <new_uid>)
# ==============================================================================

async def _read_transfer_snapshot(conn, uid: int) -> Dict[str, Any]:
    """Reads a complete cross-game stats snapshot for a user inside an open connection."""
    bot_row = await conn.fetchrow(
        "SELECT user_id, first_name, username FROM bot_users WHERE user_id = $1;",
        uid,
    )
    pw_row = await conn.fetchrow(
        "SELECT * FROM playword_users WHERE user_id = $1;",
        uid,
    )
    pw_modes = await conn.fetch(
        "SELECT * FROM playword_mode_stats WHERE user_id = $1 ORDER BY word_length;",
        uid,
    )
    pw_scores_cnt = await conn.fetchval(
        "SELECT COUNT(*) FROM playword_scores WHERE user_id = $1;",
        uid,
    )
    ab_row = await conn.fetchrow(
        "SELECT * FROM abacus_players WHERE user_id = $1;",
        uid,
    )
    cw_row = await conn.fetchrow(
        "SELECT * FROM chainword_stats WHERE user_id = $1;",
        uid,
    )

    exists = bool(bot_row or pw_row or ab_row or cw_row or pw_modes or (pw_scores_cnt or 0) > 0)

    first_name = (
        (bot_row["first_name"] if bot_row else None)
        or (pw_row["first_name"] if pw_row else None)
        or (cw_row["first_name"] if cw_row else None)
    )
    if bot_row is not None:
        raw_uname = bot_row["username"]
    else:
        raw_uname = (
            (pw_row["username"] if pw_row else None)
            or (cw_row["username"] if cw_row else None)
        )
    clean_uname = (raw_uname or "").strip().lstrip("@")
    if not clean_uname or " " in clean_uname or (clean_uname.startswith("User_") and clean_uname[5:].isdigit()):
        username = None
    else:
        username = clean_uname

    modes_map = {int(r["word_length"]): dict(r) for r in pw_modes}
    return {
        "user_id": uid,
        "exists": exists,
        "first_name": first_name,
        "username": username,
        "wordyan": {
            "exists": bool(pw_row),
            "total_games": int(pw_row["total_games"] or 0) if pw_row else 0,
            "games_won": int(pw_row["games_won"] or 0) if pw_row else 0,
            "total_score": int(pw_row["total_score"] or 0) if pw_row else 0,
            "current_streak": int(pw_row["current_streak"] or 0) if pw_row else 0,
            "best_streak": int(pw_row["best_streak"] or 0) if pw_row else 0,
            "xp": int(pw_row["xp"] or 0) if pw_row else 0,
            "fastest_time": pw_row["fastest_time"] if pw_row else None,
            "wordyan_streak": int(pw_row["wordyan_streak"] or 0) if pw_row else 0,
            "wordyan_longest_streak": int(pw_row["wordyan_longest_streak"] or 0) if pw_row else 0,
            "wordyan_last_date": pw_row["wordyan_last_date"] if pw_row else None,
            "scores_count": int(pw_scores_cnt or 0),
            "modes": modes_map,
        },
        "abacus": {
            "exists": bool(ab_row),
            "total_xp": int(ab_row["total_xp"] or 0) if ab_row else 0,
            "correct_answers": int(ab_row["correct_answers"] or 0) if ab_row else 0,
            "mp_played": int(ab_row["mp_played"] or 0) if ab_row else 0,
            "mp_wins": int(ab_row["mp_wins"] or 0) if ab_row else 0,
            "full_clears": int(ab_row["full_clears"] or 0) if ab_row else 0,
            "abacus_streak": int(ab_row["abacus_streak"] or 0) if ab_row else 0,
            "abacus_longest_streak": int(ab_row["abacus_longest_streak"] or 0) if ab_row else 0,
            "abacus_last_date": ab_row["abacus_last_date"] if ab_row else None,
        },
        "chainword": {
            "exists": bool(cw_row),
            "classic_played": int(cw_row["classic_played"] or 0) if cw_row else 0,
            "classic_wins": int(cw_row["classic_wins"] or 0) if cw_row else 0,
            "elim_played": int(cw_row["elim_played"] or 0) if cw_row else 0,
            "elim_wins": int(cw_row["elim_wins"] or 0) if cw_row else 0,
            "banned_played": int(cw_row["banned_played"] or 0) if cw_row else 0,
            "banned_wins": int(cw_row["banned_wins"] or 0) if cw_row else 0,
            "required_played": int(cw_row["required_played"] or 0) if cw_row else 0,
            "required_wins": int(cw_row["required_wins"] or 0) if cw_row else 0,
            "chaos_played": int(cw_row["chaos_played"] or 0) if cw_row else 0,
            "chaos_wins": int(cw_row["chaos_wins"] or 0) if cw_row else 0,
            "words_played": int(cw_row["words_played"] or 0) if cw_row else 0,
            "longest_word": str((cw_row["longest_word"] or "") if cw_row else ""),
            "chain_streak": int(cw_row["chain_streak"] or 0) if cw_row else 0,
            "chain_longest_streak": int(cw_row["chain_longest_streak"] or 0) if cw_row else 0,
            "chain_last_date": cw_row["chain_last_date"] if cw_row else None,
        },
    }


async def get_transfer_preview(old_uid: int, new_uid: int) -> Dict[str, Any]:
    """Fetches before-transfer snapshots for both old_uid and new_uid."""
    async def _op(pool):
        async with pool.acquire() as conn:
            old_snap = await _read_transfer_snapshot(conn, old_uid)
            new_snap = await _read_transfer_snapshot(conn, new_uid)
            return {"old": old_snap, "new": new_snap}

    return await run_with_db_retry(_op)


async def transfer_user_stats(old_uid: int, new_uid: int) -> Dict[str, Any]:
    """
    Atomically transfers/merges ALL stats (Wordyan, Abacus, ChainWord) from old_uid to new_uid,
    then wipes old_uid's stats across all stat tables so no duplicates remain on leaderboards.
    """
    if old_uid == new_uid:
        raise ValueError("Source and destination user IDs must be different.")

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                before_old = await _read_transfer_snapshot(conn, old_uid)
                if not before_old["exists"]:
                    raise ValueError(f"Source user {old_uid} does not exist in the database.")
                before_new = await _read_transfer_snapshot(conn, new_uid)

                fallback_fname = before_new["first_name"] or before_old["first_name"]
                fallback_uname = before_new["username"] or before_old["username"]

                # Ensure new_uid exists in bot_users
                await conn.execute(
                    """
                    INSERT INTO bot_users (user_id, first_name, username)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (user_id) DO NOTHING;
                    """,
                    new_uid,
                    fallback_fname,
                    fallback_uname,
                )

                # 1. WORDYAN TRANSFER (playword_users, playword_mode_stats, playword_scores)
                old_w = before_old["wordyan"]
                new_w = before_new["wordyan"]
                if old_w["exists"] or old_w["modes"] or old_w["scores_count"] > 0:
                    await conn.execute(
                        """
                        INSERT INTO playword_users (user_id, first_name, username)
                        VALUES ($1, $2, $3)
                        ON CONFLICT (user_id) DO NOTHING;
                        """,
                        new_uid,
                        fallback_fname,
                        fallback_uname,
                    )

                    for wl, m in old_w["modes"].items():
                        await conn.execute(
                            """
                            INSERT INTO playword_mode_stats (
                                user_id, word_length, games, wins, points, best_points, attempts_sum
                            )
                            VALUES ($1, $2, $3, $4, $5, $6, $7)
                            ON CONFLICT (user_id, word_length) DO UPDATE
                            SET games = playword_mode_stats.games + $3,
                                wins = playword_mode_stats.wins + $4,
                                points = playword_mode_stats.points + $5,
                                best_points = GREATEST(playword_mode_stats.best_points, $6),
                                attempts_sum = playword_mode_stats.attempts_sum + $7;
                            """,
                            new_uid,
                            int(wl),
                            int(m.get("games") or 0),
                            int(m.get("wins") or 0),
                            int(m.get("points") or 0),
                            int(m.get("best_points") or 0),
                            int(m.get("attempts_sum") or 0),
                        )

                    # Move all daily/weekly/monthly/lifetime score records
                    await conn.execute(
                        "UPDATE playword_scores SET user_id = $1 WHERE user_id = $2;",
                        new_uid,
                        old_uid,
                    )

                    mode_sum = await conn.fetchval(
                        """
                        SELECT COALESCE(SUM(points), 0)
                        FROM playword_mode_stats
                        WHERE user_id = $1 AND word_length IN (4, 5, 6);
                        """,
                        new_uid,
                    )
                    merged_games = new_w["total_games"] + old_w["total_games"]
                    merged_wins = new_w["games_won"] + old_w["games_won"]
                    merged_score = max(int(mode_sum or 0), new_w["total_score"] + old_w["total_score"])
                    merged_cur_streak = max(new_w["current_streak"], old_w["current_streak"])
                    merged_best_streak = max(new_w["best_streak"], old_w["best_streak"])

                    old_ft = old_w["fastest_time"]
                    new_ft = new_w["fastest_time"]
                    if old_ft is not None and new_ft is not None:
                        merged_ft = min(float(old_ft), float(new_ft))
                    else:
                        merged_ft = old_ft if new_ft is None else new_ft

                    merged_w_streak, merged_w_longest, merged_w_last = _merge_daily_streaks(
                        new_w["wordyan_streak"], new_w["wordyan_longest_streak"], new_w["wordyan_last_date"],
                        old_w["wordyan_streak"], old_w["wordyan_longest_streak"], old_w["wordyan_last_date"],
                    )

                    await conn.execute(
                        """
                        UPDATE playword_users
                        SET total_games = $1,
                            games_won = $2,
                            total_score = $3,
                            xp = $3,
                            current_streak = $4,
                            best_streak = $5,
                            fastest_time = $6,
                            wordyan_streak = $7,
                            wordyan_longest_streak = $8,
                            wordyan_last_date = $9
                        WHERE user_id = $10;
                        """,
                        merged_games,
                        merged_wins,
                        merged_score,
                        merged_cur_streak,
                        merged_best_streak,
                        merged_ft,
                        merged_w_streak,
                        merged_w_longest,
                        merged_w_last,
                        new_uid,
                    )

                    # Wipe old_uid Wordyan stats
                    await conn.execute(
                        "DELETE FROM playword_mode_stats WHERE user_id = $1;",
                        old_uid,
                    )
                    await conn.execute(
                        """
                        UPDATE playword_users
                        SET total_games = 0,
                            games_won = 0,
                            total_score = 0,
                            current_streak = 0,
                            best_streak = 0,
                            xp = 0,
                            fastest_time = NULL,
                            wordyan_streak = 0,
                            wordyan_longest_streak = 0,
                            wordyan_last_date = NULL
                        WHERE user_id = $1;
                        """,
                        old_uid,
                    )

                # 2. ABACUS TRANSFER (abacus_players)
                old_a = before_old["abacus"]
                new_a = before_new["abacus"]
                if old_a["exists"]:
                    ab_uname = fallback_uname or f"User_{new_uid}"
                    merged_a_streak, merged_a_longest, merged_a_last = _merge_daily_streaks(
                        new_a["abacus_streak"], new_a["abacus_longest_streak"], new_a["abacus_last_date"],
                        old_a["abacus_streak"], old_a["abacus_longest_streak"], old_a["abacus_last_date"],
                    )
                    await conn.execute(
                        """
                        INSERT INTO abacus_players (
                            user_id, username, total_xp, correct_answers, mp_played, mp_wins
                        )
                        VALUES ($1, $2, 0, 0, 0, 0)
                        ON CONFLICT (user_id) DO NOTHING;
                        """,
                        new_uid,
                        ab_uname,
                    )
                    await conn.execute(
                        """
                        UPDATE abacus_players
                        SET total_xp = total_xp + $1,
                            correct_answers = correct_answers + $2,
                            mp_played = mp_played + $3,
                            mp_wins = mp_wins + $4,
                            full_clears = COALESCE(full_clears, 0) + $5,
                            abacus_streak = $6,
                            abacus_longest_streak = $7,
                            abacus_last_date = $8
                        WHERE user_id = $9;
                        """,
                        old_a["total_xp"],
                        old_a["correct_answers"],
                        old_a["mp_played"],
                        old_a["mp_wins"],
                        old_a["full_clears"],
                        merged_a_streak,
                        merged_a_longest,
                        merged_a_last,
                        new_uid,
                    )
                    await conn.execute(
                        """
                        UPDATE abacus_players
                        SET total_xp = 0,
                            correct_answers = 0,
                            mp_played = 0,
                            mp_wins = 0,
                            full_clears = 0,
                            abacus_streak = 0,
                            abacus_longest_streak = 0,
                            abacus_last_date = NULL
                        WHERE user_id = $1;
                        """,
                        old_uid,
                    )

                # 3. CHAINWORD TRANSFER (chainword_stats)
                old_c = before_old["chainword"]
                new_c = before_new["chainword"]
                if old_c["exists"]:
                    merged_c_streak, merged_c_longest, merged_c_last = _merge_daily_streaks(
                        new_c["chain_streak"], new_c["chain_longest_streak"], new_c["chain_last_date"],
                        old_c["chain_streak"], old_c["chain_longest_streak"], old_c["chain_last_date"],
                    )
                    await conn.execute(
                        """
                        INSERT INTO chainword_stats (
                            user_id, username, first_name,
                            classic_played, classic_wins,
                            elim_played, elim_wins,
                            banned_played, banned_wins,
                            required_played, required_wins,
                            chaos_played, chaos_wins,
                            words_played, longest_word,
                            chain_streak, chain_longest_streak, chain_last_date
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17, $18)
                        ON CONFLICT (user_id) DO UPDATE
                        SET classic_played = chainword_stats.classic_played + $4,
                            classic_wins = chainword_stats.classic_wins + $5,
                            elim_played = chainword_stats.elim_played + $6,
                            elim_wins = chainword_stats.elim_wins + $7,
                            banned_played = chainword_stats.banned_played + $8,
                            banned_wins = chainword_stats.banned_wins + $9,
                            required_played = chainword_stats.required_played + $10,
                            required_wins = chainword_stats.required_wins + $11,
                            chaos_played = chainword_stats.chaos_played + $12,
                            chaos_wins = chainword_stats.chaos_wins + $13,
                            words_played = chainword_stats.words_played + $14,
                            longest_word = CASE
                                WHEN LENGTH($15) > LENGTH(COALESCE(chainword_stats.longest_word, ''))
                                    THEN $15
                                ELSE COALESCE(chainword_stats.longest_word, '')
                            END,
                            chain_streak = $16,
                            chain_longest_streak = $17,
                            chain_last_date = $18;
                        """,
                        new_uid,
                        fallback_uname,
                        fallback_fname,
                        old_c["classic_played"],
                        old_c["classic_wins"],
                        old_c["elim_played"],
                        old_c["elim_wins"],
                        old_c["banned_played"],
                        old_c["banned_wins"],
                        old_c["required_played"],
                        old_c["required_wins"],
                        old_c["chaos_played"],
                        old_c["chaos_wins"],
                        old_c["words_played"],
                        old_c["longest_word"],
                        merged_c_streak,
                        merged_c_longest,
                        merged_c_last,
                    )
                    await conn.execute(
                        """
                        UPDATE chainword_stats
                        SET classic_played = 0, classic_wins = 0,
                            elim_played = 0, elim_wins = 0,
                            banned_played = 0, banned_wins = 0,
                            required_played = 0, required_wins = 0,
                            chaos_played = 0, chaos_wins = 0,
                            words_played = 0, longest_word = '',
                            chain_streak = 0, chain_longest_streak = 0, chain_last_date = NULL
                        WHERE user_id = $1;
                        """,
                        old_uid,
                    )

                after_old = await _read_transfer_snapshot(conn, old_uid)
                after_new = await _read_transfer_snapshot(conn, new_uid)
                return {
                    "before_old": before_old,
                    "before_new": before_new,
                    "after_old": after_old,
                    "after_new": after_new,
                }

    return await run_with_db_retry(_op)


# ==============================================================================
# PER-GAME DAILY STREAK TRACKING (IST Asia/Kolkata)
# ==============================================================================

_STREAK_GAME_MAP: Dict[str, Tuple[str, str, str, str]] = {
    "wordyan": ("playword_users", "wordyan_streak", "wordyan_longest_streak", "wordyan_last_date"),
    "abacus": ("abacus_players", "abacus_streak", "abacus_longest_streak", "abacus_last_date"),
    "chain": ("chainword_stats", "chain_streak", "chain_longest_streak", "chain_last_date"),
}


def compute_next_daily_streak(
    current_streak: int,
    longest_streak: int,
    last_date: Optional[date],
    today_ist: date,
) -> Tuple[int, int, date]:
    """Pure IST daily streak transition helper."""
    if last_date == today_ist:
        new_streak = max(1, int(current_streak or 0)) if current_streak else 1
        return new_streak, max(int(longest_streak or 0), new_streak), today_ist
    if last_date == (today_ist - timedelta(days=1)):
        new_streak = max(0, int(current_streak or 0)) + 1
    else:
        new_streak = 1
    new_longest = max(int(longest_streak or 0), new_streak)
    return new_streak, new_longest, today_ist


def _merge_daily_streaks(
    new_streak: int,
    new_longest: int,
    new_last: Optional[date],
    old_streak: int,
    old_longest: int,
    old_last: Optional[date],
) -> Tuple[int, int, Optional[date]]:
    """Merges two daily streak states cleanly during /transferstats."""
    best_longest = max(int(new_longest or 0), int(old_longest or 0))
    if new_last is None and old_last is None:
        return max(int(new_streak or 0), int(old_streak or 0)), best_longest, None
    if new_last is None:
        return int(old_streak or 0), best_longest, old_last
    if old_last is None:
        return int(new_streak or 0), best_longest, new_last
    if old_last > new_last:
        return int(old_streak or 0), best_longest, old_last
    if new_last > old_last:
        return int(new_streak or 0), best_longest, new_last
    return max(int(new_streak or 0), int(old_streak or 0)), best_longest, new_last


async def record_game_streak(user_id: int, game: str) -> Tuple[int, int]:
    """
    Records a daily play/solve streak for `game` ('wordyan', 'abacus', or 'chain')
    in IST (Asia/Kolkata). Returns (current_streak, longest_streak).
    """
    spec = _STREAK_GAME_MAP.get(game)
    if not spec:
        raise ValueError(f"Unknown streak game: {game!r}")
    table, s_col, l_col, d_col = spec
    today_ist = datetime.now(_IST_TZ).date()

    async def _op(pool):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    f"INSERT INTO {table} (user_id) VALUES ($1) ON CONFLICT (user_id) DO NOTHING;",
                    user_id,
                )
                row = await conn.fetchrow(
                    f"SELECT {s_col}, {l_col}, {d_col} FROM {table} WHERE user_id = $1 FOR UPDATE;",
                    user_id,
                )
                cur_s = int(row[s_col] or 0) if row else 0
                cur_l = int(row[l_col] or 0) if row else 0
                last_d = row[d_col] if row else None

                if last_d == today_ist and cur_s > 0:
                    return cur_s, max(cur_l, cur_s)

                new_s, new_l, new_d = compute_next_daily_streak(cur_s, cur_l, last_d, today_ist)
                await conn.execute(
                    f"UPDATE {table} SET {s_col} = $1, {l_col} = $2, {d_col} = $3 WHERE user_id = $4;",
                    new_s,
                    new_l,
                    new_d,
                    user_id,
                )
                return new_s, new_l

    return await run_with_db_retry(_op)
