"""Логика сессий трекинга: start_session, stop_session, подсчёт времени и суммы"""
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from db.models import User
from db.repositories import time_session as ts_repo
from db.repositories import user as user_repo


class AlreadyTrackingError(Exception):
    def __init__(self, session):
        self.session = session


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    """Привести к timezone-aware UTC (SQLite возвращает naive, PostgreSQL — aware)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def calc_duration_min(started_at: datetime, ended_at: datetime) -> int:
    start = _ensure_utc(started_at)
    end = _ensure_utc(ended_at)
    delta = end - start
    return max(0, int(delta.total_seconds() / 60))


async def get_active_session(session: AsyncSession, user_id: int):
    return await ts_repo.get_active(session, user_id)


async def start_session(
    session: AsyncSession,
    user_id: int,
    task_id: UUID,
    started_at: datetime | None = None,
):
    active = await ts_repo.get_active(session, user_id)
    if active:
        raise AlreadyTrackingError(active)
    user = await user_repo.get_by_id(session, user_id)
    if not user:
        raise ValueError("User or rate not found")
    rate = user.rate_per_hour if user.rate_per_hour is not None else Decimal(0)
    started = started_at or utcnow()
    return await ts_repo.create(
        session,
        user_id=user_id,
        task_id=task_id,
        started_at=started,
        rate_snapshot=rate,
        is_manual=False,
    )


async def stop_session(
    session: AsyncSession,
    user_id: int,
    ended_at: datetime | None = None,
):
    active = await ts_repo.get_active(session, user_id)
    if not active:
        return None
    ended = ended_at or utcnow()
    duration_min = calc_duration_min(active.started_at, ended)
    amount = (Decimal(duration_min) / Decimal(60)) * (active.rate_snapshot or Decimal(0))
    await ts_repo.finish(
        session,
        time_session_id=active.id,
        ended_at=ended,
        duration_min=duration_min,
        amount=amount,
    )
    return active  # возвращаем сессию с обновлёнными полями после flush (перезагрузить для amount/duration)


async def add_manual_entry(
    session: AsyncSession,
    user_id: int,
    task_id: UUID,
    started_at: datetime,
    ended_at: datetime,
) -> "TimeSession":
    from db.models import TimeSession

    user = await user_repo.get_by_id(session, user_id)
    if not user:
        raise ValueError("User or rate not found")
    rate = user.rate_per_hour if user.rate_per_hour is not None else Decimal(0)
    duration_min = calc_duration_min(started_at, ended_at)
    amount = (Decimal(duration_min) / Decimal(60)) * rate
    ts = await ts_repo.create(
        session,
        user_id=user_id,
        task_id=task_id,
        started_at=started_at,
        rate_snapshot=rate,
        is_manual=True,
    )
    await ts_repo.finish(
        session,
        time_session_id=ts.id,
        ended_at=ended_at,
        duration_min=duration_min,
        amount=amount,
    )
    return ts
