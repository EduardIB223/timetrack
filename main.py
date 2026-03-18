"""
TimeTrack Bot — точка входа.
Запуск: python main.py
"""
import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage
from loguru import logger
from redis.asyncio import Redis

from bot.handlers import admin, projects, registration, settings, start, stats, tracking
from bot.middlewares.auth import AuthMiddleware
from config.settings import get_settings
from db.session import create_engine_and_factory, init_db

# Перехват стандартного логгера в loguru
logging.basicConfig(level=logging.INFO)
logger.remove()
logger.add(sys.stderr, level="INFO")


async def on_startup(bot: Bot, session_factory, redis: Redis | None = None):
    """Инициализация БД и данные бота."""
    cfg = get_settings()
    engine, _ = create_engine_and_factory(cfg.DATABASE_URL)
    await init_db(engine)
    await engine.dispose()
    # session_factory передаётся в хендлеры через AuthMiddleware (data["session_factory"])
    # Создать суперадмина в БД если нет
    async with session_factory() as session:
        from db.repositories import user as user_repo
        from db.models import UserRole, UserStatus
        super_id = cfg.SUPERADMIN_TG_ID
        existing = await user_repo.get_by_id(session, super_id)
        if not existing:
            await user_repo.create(
                session,
                user_id=super_id,
                full_name="Superadmin",
                email="superadmin@local",
                username=None,
            )
            await user_repo.set_role(session, super_id, UserRole.superadmin)
            from decimal import Decimal
            await user_repo.set_approved(session, super_id, Decimal("0"))
            await session.commit()
        elif existing.status != "active":
            await user_repo.set_approved(session, super_id, existing.rate_per_hour or 0)
            await session.commit()


async def main():
    cfg = get_settings()
    redis_url = (cfg.REDIS_URL or "").strip()
    if redis_url:
        redis = Redis.from_url(redis_url, decode_responses=True)
        storage = RedisStorage(redis=redis)
    else:
        redis = None
        storage = MemoryStorage()
        logger.info("FSM: MemoryStorage (REDIS_URL не задан)")
    engine, session_factory = create_engine_and_factory(cfg.DATABASE_URL)

    bot = Bot(
        token=cfg.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=storage)

    dp.message.middleware(AuthMiddleware(session_factory))
    dp.callback_query.middleware(AuthMiddleware(session_factory))

    # tracking первым, чтобы «лд» точно обрабатывался до других message-хендлеров
    dp.include_router(tracking.router)
    dp.include_router(start.router)
    dp.include_router(registration.router)
    dp.include_router(projects.router)
    dp.include_router(stats.router)
    dp.include_router(settings.router)
    dp.include_router(admin.router)

    await on_startup(bot, session_factory, redis=redis)

    from scheduler.tasks import setup_scheduler
    scheduler = setup_scheduler(bot, session_factory)
    scheduler.start()

    try:
        if cfg.is_webhook:
            logger.info("Bot starting in WEBHOOK mode (updates via HTTP)")
            from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
            from aiohttp import web
            app = web.Application()
            webhook_request_handler = SimpleRequestHandler(
                dispatcher=dp,
                bot=bot,
            )
            webhook_request_handler.register(app, path=cfg.WEBHOOK_PATH)
            setup_application(app, dp, bot=bot)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "0.0.0.0", 8080)
            await site.start()
            try:
                await asyncio.Event().wait()
            finally:
                await runner.cleanup()
        else:
            logger.info("Bot starting in POLLING mode — waiting for messages from Telegram...")
            await dp.start_polling(bot)
    finally:
        if redis is not None:
            await redis.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
