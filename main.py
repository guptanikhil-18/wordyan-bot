"""
main.py
-------
Entry point for the unified WORDYAN Telegram bot (aiogram v3 + asyncpg + Render health server).
"""

import asyncio
import html
import logging
import traceback
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent, BotCommand, BotCommandScopeChat

from config import BOT_TOKEN, PRIMARY_OWNER_ID, ADMIN_IDS, PORT
from database import init_db, close_db_pool
from database.wordyan_repo import get_all_words
from middlewares import AccessControlMiddleware, load_maintenance_state
from handlers import (
    common_router,
    admin_router,
    wordyan_router,
    abacus_solo_router,
    abacus_mp_router,
    chainword_router,
)
from handlers.wordyan import wordyan_engine
from handlers.chainword import CHAIN_WORDS, init_chain_dictionary

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("wordyan")


# ==============================================================================
# RENDER HEALTH CHECK WEB SERVER
# ==============================================================================

async def _handle_ping(_request: web.Request) -> web.Response:
    return web.Response(text="WORDYAN Bot is Running!")


async def _handle_health(_request: web.Request) -> web.Response:
    return web.Response(
        text='{"status":"ok"}',
        status=200,
        content_type="application/json",
    )


async def _start_health_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_get("/", _handle_ping)
    app.router.add_get("/health", _handle_health)
    app.router.add_get("/healthz", _handle_ping)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info(f"Health check web server running on port {PORT}")
    return runner


# ==============================================================================
# TELEGRAM SLASH-COMMAND MENU REGISTRATION
# ==============================================================================

USER_COMMANDS = [
    BotCommand(command="start", description="Open Wordyan & Abacus Hub"),
    BotCommand(command="help", description="Game rules & complete guide"),
    BotCommand(command="commands", description="List all commands by category"),
    BotCommand(command="st", description="Start Wordyan (choose 4L / 5L / 6L)"),
    BotCommand(command="new4", description="Start 4-letter Wordyan"),
    BotCommand(command="new5", description="Start 5-letter Wordyan"),
    BotCommand(command="new6", description="Start 6-letter Wordyan"),
    BotCommand(command="cancelword", description="Cancel active Wordyan game"),
    BotCommand(command="game", description="Start Abacus Solo Classic"),
    BotCommand(command="room", description="Create Abacus Battle Royale room"),
    BotCommand(command="leaveroom", description="Leave Abacus Battle Royale room"),
    BotCommand(command="cancelroom", description="Cancel Abacus Battle Royale room"),
    BotCommand(command="cancel", description="Cancel active game"),
    BotCommand(command="chain", description="Start ChainWord multiplayer game"),
    BotCommand(command="join", description="Join open ChainWord lobby"),
    BotCommand(command="flee", description="Leave ChainWord lobby or match"),
    BotCommand(command="cancelchain", description="Cancel active ChainWord game"),
    BotCommand(command="chainstats", description="View ChainWord player stats"),
    BotCommand(command="profile", description="View Wordyan & Abacus profile"),
    BotCommand(command="leaderboard", description="View leaderboards"),
]

ADMIN_COMMANDS = [
    BotCommand(command="owner", description="[Owner] Owner & admin manual"),
    BotCommand(command="addadmin", description="[Owner] Add sub-admin"),
    BotCommand(command="removeadmin", description="[Owner] Remove sub-admin"),
    BotCommand(command="admins", description="[Admin] List owners & sub-admins"),
    BotCommand(command="groups", description="[Admin] View registered arenas"),
    BotCommand(command="botstats", description="[Admin] System & DB metrics"),
    BotCommand(command="maintenance", description="[Admin] Toggle maintenance mode"),
    BotCommand(command="broadcast", description="[Admin] Broadcast to all chats"),
    BotCommand(command="ban", description="[Admin] Ban user from bot"),
    BotCommand(command="unban", description="[Admin] Unban user"),
    BotCommand(command="playerinfo", description="[Admin] Inspect player stats"),
    BotCommand(command="activematches", description="[Admin] View active games & rooms"),
    BotCommand(command="stopmatch", description="[Admin] Force-stop match in chat"),
    BotCommand(command="setxp", description="[Admin] Set Wordyan/Abacus XP"),
    BotCommand(command="setwordxp", description="[Admin] Set Wordyan XP"),
    BotCommand(command="setabacusxp", description="[Admin] Set Abacus XP"),
    BotCommand(command="addxp", description="[Admin] Add Wordyan/Abacus XP"),
    BotCommand(command="addwordxp", description="[Admin] Add Wordyan XP"),
    BotCommand(command="addabacusxp", description="[Admin] Add Abacus XP"),
    BotCommand(command="resetstats", description="[Admin] Reset player stats"),
    BotCommand(command="setstats", description="[Admin] Interactive player stats editor"),
    BotCommand(command="setchainstats", description="[Admin] Interactive ChainWord stats editor"),
    BotCommand(command="transferstats", description="Transfer user stats (Admin DM)"),
    BotCommand(command="addword", description="[Admin] Add word to dictionary"),
    BotCommand(command="delword", description="[Admin] Remove word from dictionary"),
    BotCommand(command="addchainword", description="[Admin] Add word to ChainWord dictionary"),
    BotCommand(command="delchainword", description="[Admin] Remove word from ChainWord dictionary"),
]


async def _register_bot_commands(bot: Bot) -> None:
    try:
        await bot.set_my_commands(USER_COMMANDS)
        logger.info(f"Registered {len(USER_COMMANDS)} default slash commands.")
    except Exception as e:
        logger.warning(f"Could not register default slash commands: {e}")

    if ADMIN_IDS:
        admin_scope_commands = USER_COMMANDS + ADMIN_COMMANDS
        for admin_id in ADMIN_IDS:
            try:
                await bot.set_my_commands(
                    admin_scope_commands,
                    scope=BotCommandScopeChat(chat_id=admin_id),
                )
                logger.info(f"Registered admin slash commands for chat_id={admin_id}.")
            except Exception as e:
                logger.warning(f"Could not register admin slash commands for {admin_id}: {e}")


# ==============================================================================
# MAIN BOT LIFECYCLE
# ==============================================================================

async def main() -> None:
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN is not set! Add it to your .env or environment variables.")

    # 1. Initialize PostgreSQL & load caches
    await init_db()
    logger.info("PostgreSQL database initialized.")

    await load_maintenance_state()
    words = await get_all_words()
    wordyan_engine.load_cache(words)

    chain_words_count = await init_chain_dictionary()
    logger.info(f"Loaded {chain_words_count} ChainWord words into memory.")

    merged_guesses = wordyan_engine.merge_allowed_guesses(CHAIN_WORDS)
    total_guesses = sum(len(v) for v in wordyan_engine.allowed_guesses.values())
    logger.info(
        f"Loaded {len(words)} Wordyan DB words + {merged_guesses:,} ChainWord 4L/5L/6L guesses "
        f"({total_guesses:,} total allowed guesses)."
    )

    # 2. Start Render health check server
    web_runner = await _start_health_server()

    # 3. Configure aiogram Bot & Dispatcher
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())

    # Unified access middleware (chat/user tracking, bans, maintenance)
    access_mw = AccessControlMiddleware()
    dp.message.middleware(access_mw)
    dp.callback_query.middleware(access_mw)

    # Global error handler -> Owner DM crash alert
    @dp.error()
    async def on_error(event: ErrorEvent) -> None:
        logger.error("Unhandled exception while handling update:", exc_info=event.exception)
        if PRIMARY_OWNER_ID:
            tb_string = "".join(
                traceback.format_exception(None, event.exception, event.exception.__traceback__)
            )
            err_preview = html.escape(tb_string[-3000:])
            try:
                await bot.send_message(
                    chat_id=PRIMARY_OWNER_ID,
                    text=f"🚨 <b>WORDYAN SYSTEM CRASH ALERT</b>\n━━━━━━━━━━━━━━━━\n<blockquote><pre>{err_preview}</pre></blockquote>",
                    parse_mode="HTML",
                )
            except Exception:
                pass

    # Register isolated routers
    dp.include_router(common_router)
    dp.include_router(admin_router)
    dp.include_router(chainword_router)
    dp.include_router(wordyan_router)
    dp.include_router(abacus_mp_router)
    dp.include_router(abacus_solo_router)

    # Register Telegram "/" slash-command menus
    await _register_bot_commands(bot)

    # Notify primary owner on startup
    if PRIMARY_OWNER_ID:
        try:
            await bot.send_message(
                chat_id=PRIMARY_OWNER_ID,
                text=(
                    f"🤖 <b>SYSTEM ONLINE</b>\n"
                    f"━━━━━━━━━━━━━━━━\n"
                    f"<blockquote>🎮 <b>WORDYAN ENGINE</b>\n"
                    f"• <b>Status:</b> 🟢 Active\n"
                    f"• <b>Database:</b> 🟢 Connected\n"
                    f"• <b>Wordyan Words:</b> <code>{total_guesses:,}</code> <i>(Targets: {len(words):,})</i>\n"
                    f"• <b>ChainWord Words:</b> <code>{chain_words_count:,}</code>\n"
                    f"🟢 <b>Bot Operational</b></blockquote>"
                ),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning(f"Could not send startup alert: {e}")

    logger.info("WORDYAN Bot polling started!")
    try:
        await dp.start_polling(
            bot,
            drop_pending_updates=True,
            allowed_updates=["message", "callback_query", "my_chat_member", "chat_member"],
        )
    finally:
        await web_runner.cleanup()
        await close_db_pool()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("WORDYAN Bot stopped.")
