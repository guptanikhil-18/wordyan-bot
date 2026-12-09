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

from typing import Optional, List, Dict, Any, Tuple
from config import ADMIN_IDS
from database.connection import run_with_db_retry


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
