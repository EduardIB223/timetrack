"""Async session factory and dependency"""
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.asyncio import AsyncEngine

from db.models import Base


def create_engine_and_factory(database_url: str) -> tuple[AsyncEngine, Any]:
    is_sqlite = database_url.startswith("sqlite")
    kwargs: dict = {
        "echo": False,
        "pool_pre_ping": not is_sqlite,
    }
    if not is_sqlite:
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10
    engine = create_async_engine(database_url, **kwargs)
    factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    return engine, factory


async def get_db(session_factory) -> AsyncGenerator[AsyncSession, None]:
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Миграция BIGINT только для PostgreSQL (SQLite INTEGER достаточен для Telegram id)
        if engine.dialect.name == "postgresql":
            from sqlalchemy import text
            for stmt in (
                "ALTER TABLE users ALTER COLUMN id TYPE BIGINT",
                "ALTER TABLE projects ALTER COLUMN user_id TYPE BIGINT",
                "ALTER TABLE time_sessions ALTER COLUMN user_id TYPE BIGINT",
            ):
                try:
                    await conn.execute(text(stmt))
                except Exception:
                    pass  # колонка уже BIGINT или таблица пустая
