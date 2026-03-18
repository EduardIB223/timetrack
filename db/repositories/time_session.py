"""TimeSession repository and active session lookup"""
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import TimeSession


async def get_by_id(session: AsyncSession, session_id: UUID) -> TimeSession | None:
    result = await session.execute(
        select(TimeSession).where(TimeSession.id == session_id)
    )
    return result.scalar_one_or_none()


async def get_active(session: AsyncSession, user_id: int) -> TimeSession | None:
    result = await session.execute(
        select(TimeSession)
        .where(TimeSession.user_id == user_id, TimeSession.ended_at.is_(None))
        .order_by(TimeSession.started_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create(
    session: AsyncSession,
    user_id: int,
    task_id: UUID,
    started_at: datetime,
    rate_snapshot: Decimal,
    is_manual: bool = False,
) -> TimeSession:
    ts = TimeSession(
        user_id=user_id,
        task_id=task_id,
        started_at=started_at,
        rate_snapshot=rate_snapshot,
        is_manual=is_manual,
    )
    session.add(ts)
    await session.flush()
    return ts


async def finish(
    session: AsyncSession,
    time_session_id: UUID,
    ended_at: datetime,
    duration_min: int,
    amount: Decimal,
) -> TimeSession:
    ts = await get_by_id(session, time_session_id)
    if not ts:
        raise ValueError("TimeSession not found")
    ts.ended_at = ended_at
    ts.duration_min = duration_min
    ts.amount = amount
    await session.flush()
    return ts


async def list_by_user(
    session: AsyncSession,
    user_id: int,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> list[TimeSession]:
    q = (
        select(TimeSession)
        .where(TimeSession.user_id == user_id, TimeSession.ended_at.isnot(None))
        .order_by(TimeSession.started_at.desc())
    )
    if from_date:
        q = q.where(TimeSession.started_at >= from_date)
    if to_date:
        q = q.where(TimeSession.started_at <= to_date)
    result = await session.execute(q)
    return list(result.scalars().all())


async def list_by_task(session: AsyncSession, task_id: UUID) -> list[TimeSession]:
    result = await session.execute(
        select(TimeSession)
        .where(TimeSession.task_id == task_id, TimeSession.ended_at.isnot(None))
        .order_by(TimeSession.started_at.desc())
    )
    return list(result.scalars().all())


async def update(
    session: AsyncSession,
    time_session_id: UUID,
    user_id: int,
    started_at: datetime,
    ended_at: datetime,
    duration_min: int,
    amount: Decimal,
) -> TimeSession | None:
    """Обновляет завершённую запись времени. Возвращает сессию или None если не найдена/не своя."""
    ts = await get_by_id(session, time_session_id)
    if not ts or ts.user_id != user_id or ts.ended_at is None:
        return None
    ts.started_at = started_at
    ts.ended_at = ended_at
    ts.duration_min = duration_min
    ts.amount = amount
    await session.flush()
    return ts


async def delete(session: AsyncSession, time_session_id: UUID, user_id: int) -> bool:
    """Удаляет запись времени. Возвращает True если удалена, False если не найдена или не своя."""
    ts = await get_by_id(session, time_session_id)
    if not ts or ts.user_id != user_id:
        return False
    await session.delete(ts)
    await session.flush()
    return True


async def total_minutes_by_user_period(
    session: AsyncSession,
    user_id: int,
    from_date: datetime,
    to_date: datetime,
) -> int:
    result = await session.execute(
        select(func.coalesce(func.sum(TimeSession.duration_min), 0)).where(
            TimeSession.user_id == user_id,
            TimeSession.ended_at.isnot(None),
            TimeSession.started_at >= from_date,
            TimeSession.started_at <= to_date,
        )
    )
    return int(result.scalar() or 0)
