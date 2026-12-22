"""
database/connection.py
----------------------
Manages the asyncpg connection pool and safely initializes all PostgreSQL tables.
Existing data in playword_* and abacus_players is preserved using
CREATE TABLE IF NOT EXISTS and ALTER TABLE ... ADD COLUMN IF NOT EXISTS.
"""

from typing import Awaitable, Callable, Optional, TypeVar
import asyncpg

from config import DATABASE_URL

_pool: Optional[asyncpg.Pool] = None
T = TypeVar("T")

_RETRYABLE_DB_ERRORS = (
    asyncpg.exceptions.ConnectionDoesNotExistError,
    asyncpg.exceptions.InterfaceError,
    ConnectionResetError,
)


def _normalize_dsn(raw_url: str) -> str:
    dsn = raw_url.strip()
    if dsn.startswith("postgres://"):
        dsn = dsn.replace("postgres://", "postgresql://", 1)
    if "channel_binding" in dsn:
        dsn = dsn.split("&channel_binding")[0]
    return dsn


async def get_db_pool() -> asyncpg.Pool:
    """Returns the shared asyncpg connection pool, creating or recreating it if closed."""
    global _pool
    if _pool is None or getattr(_pool, "_closed", False):
        if not DATABASE_URL:
            raise ValueError("DATABASE_URL environment variable is not set!")
        dsn = _normalize_dsn(DATABASE_URL)
        _pool = await asyncpg.create_pool(
            dsn=dsn,
            min_size=1,
            max_size=10,
            max_inactive_connection_lifetime=45,
            command_timeout=15,
            timeout=15,
            statement_cache_size=0,
        )
    return _pool


async def run_with_db_retry(operation: Callable[[asyncpg.Pool], Awaitable[T]]) -> T:
    """Executes a DB pool operation and retries once on transient dropped connections."""
    global _pool
    for attempt in range(2):
        pool = await get_db_pool()
        try:
            return await operation(pool)
        except _RETRYABLE_DB_ERRORS as exc:
            if attempt == 0:
                if getattr(_pool, "_closed", False) or "pool is closed" in str(exc).lower():
                    _pool = None
                continue
            raise
    raise RuntimeError("Unreachable DB retry state")


async def close_db_pool() -> None:
    """Gracefully closes the asyncpg connection pool."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def init_db() -> None:
    """Creates missing tables/columns safely without overwriting existing records."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        # ------------------------------------------------------------------
        # 1. UNIFIED BOT TABLES (Users, Bans, Admins, Chats, Settings)
        # ------------------------------------------------------------------
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS bot_users (
                user_id BIGINT PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                is_banned BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS bot_admins (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                added_by BIGINT,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
            );
            ALTER TABLE bot_admins ADD COLUMN IF NOT EXISTS username TEXT;
            ALTER TABLE bot_admins ADD COLUMN IF NOT EXISTS added_by BIGINT;
            ALTER TABLE bot_admins ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP;

            CREATE TABLE IF NOT EXISTS bot_chats (
                chat_id BIGINT PRIMARY KEY,
                chat_type TEXT,
                title TEXT,
                username TEXT,
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
            );
            ALTER TABLE bot_chats ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP;
            ALTER TABLE bot_chats ADD COLUMN IF NOT EXISTS title TEXT;
            ALTER TABLE bot_chats ADD COLUMN IF NOT EXISTS username TEXT;
            ALTER TABLE bot_chats ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;
            ALTER TABLE bot_chats ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP;

            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)

        # ------------------------------------------------------------------
        # 2. WORDYAN TABLES (Preserves existing playword_* data)
        # ------------------------------------------------------------------
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS playword_words (
                word TEXT PRIMARY KEY,
                word_length INTEGER NOT NULL,
                is_guess_allowed BOOLEAN DEFAULT TRUE,
                is_target_allowed BOOLEAN DEFAULT TRUE,
                added_by BIGINT,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_playword_len ON playword_words(word_length);

            CREATE TABLE IF NOT EXISTS playword_users (
                user_id BIGINT PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                total_games INTEGER DEFAULT 0,
                games_won INTEGER DEFAULT 0,
                total_score BIGINT DEFAULT 0,
                current_streak INTEGER DEFAULT 0,
                best_streak INTEGER DEFAULT 0,
                xp BIGINT DEFAULT 0,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
            );
            ALTER TABLE playword_users ADD COLUMN IF NOT EXISTS current_streak INTEGER DEFAULT 0;
            ALTER TABLE playword_users ADD COLUMN IF NOT EXISTS best_streak INTEGER DEFAULT 0;
            ALTER TABLE playword_users ADD COLUMN IF NOT EXISTS xp BIGINT DEFAULT 0;
            ALTER TABLE playword_users ADD COLUMN IF NOT EXISTS fastest_time DOUBLE PRECISION;
            ALTER TABLE playword_users ADD COLUMN IF NOT EXISTS wordyan_streak INT DEFAULT 0;
            ALTER TABLE playword_users ADD COLUMN IF NOT EXISTS wordyan_longest_streak INT DEFAULT 0;
            ALTER TABLE playword_users ADD COLUMN IF NOT EXISTS wordyan_last_date DATE;

            CREATE TABLE IF NOT EXISTS playword_scores (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES playword_users(user_id) ON DELETE CASCADE,
                word TEXT NOT NULL,
                word_length INTEGER NOT NULL,
                attempts_used INTEGER NOT NULL,
                points_awarded INTEGER NOT NULL,
                chat_id BIGINT,
                solve_time DOUBLE PRECISION,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
            );
            ALTER TABLE playword_scores ADD COLUMN IF NOT EXISTS chat_id BIGINT;
            ALTER TABLE playword_scores ADD COLUMN IF NOT EXISTS solve_time DOUBLE PRECISION;
            CREATE INDEX IF NOT EXISTS idx_scores_time ON playword_scores(created_at);
            CREATE INDEX IF NOT EXISTS idx_scores_len ON playword_scores(word_length);
            CREATE INDEX IF NOT EXISTS idx_scores_chat ON playword_scores(chat_id);

            CREATE TABLE IF NOT EXISTS playword_mode_stats (
                user_id BIGINT NOT NULL REFERENCES playword_users(user_id) ON DELETE CASCADE,
                word_length INTEGER NOT NULL,
                games INTEGER DEFAULT 0,
                wins INTEGER DEFAULT 0,
                points BIGINT DEFAULT 0,
                best_points BIGINT DEFAULT 0,
                attempts_sum BIGINT DEFAULT 0,
                PRIMARY KEY (user_id, word_length)
            );
        """)

        # ------------------------------------------------------------------
        # 3. ABACUS TABLES (Preserves existing abacus_players data)
        # ------------------------------------------------------------------
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS abacus_players (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                total_xp INTEGER DEFAULT 0,
                correct_answers INTEGER DEFAULT 0,
                mp_played INTEGER DEFAULT 0,
                mp_wins INTEGER DEFAULT 0,
                full_clears INTEGER DEFAULT 0,
                abacus_streak INT DEFAULT 0,
                abacus_longest_streak INT DEFAULT 0,
                abacus_last_date DATE
            );
            ALTER TABLE abacus_players ADD COLUMN IF NOT EXISTS full_clears INTEGER DEFAULT 0;
            ALTER TABLE abacus_players ADD COLUMN IF NOT EXISTS abacus_streak INT DEFAULT 0;
            ALTER TABLE abacus_players ADD COLUMN IF NOT EXISTS abacus_longest_streak INT DEFAULT 0;
            ALTER TABLE abacus_players ADD COLUMN IF NOT EXISTS abacus_last_date DATE;
        """)

        # ------------------------------------------------------------------
        # 4. CHAINWORD TABLES (Isolated multiplayer ChainWord stats)
        # ------------------------------------------------------------------
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS chainword_stats (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                classic_played INTEGER DEFAULT 0,
                classic_wins INTEGER DEFAULT 0,
                elim_played INTEGER DEFAULT 0,
                elim_wins INTEGER DEFAULT 0,
                banned_played INTEGER DEFAULT 0,
                banned_wins INTEGER DEFAULT 0,
                required_played INTEGER DEFAULT 0,
                required_wins INTEGER DEFAULT 0,
                chaos_played INTEGER DEFAULT 0,
                chaos_wins INTEGER DEFAULT 0,
                words_played INTEGER DEFAULT 0,
                longest_word TEXT DEFAULT '',
                chain_streak INT DEFAULT 0,
                chain_longest_streak INT DEFAULT 0,
                chain_last_date DATE
            );
            ALTER TABLE chainword_stats ADD COLUMN IF NOT EXISTS chain_streak INT DEFAULT 0;
            ALTER TABLE chainword_stats ADD COLUMN IF NOT EXISTS chain_longest_streak INT DEFAULT 0;
            ALTER TABLE chainword_stats ADD COLUMN IF NOT EXISTS chain_last_date DATE;
        """)
