"""Агрегация статистики: день, неделя, месяц, по проектам"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import TimeSession


def user_tz_now(tz_name: str) -> datetime:
    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    return datetime.now(tz)


def day_start_end(d: date, tz_name: str):
    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    start = datetime.combine(d, datetime.min.time(), tzinfo=tz)
    end = datetime.combine(d, datetime.max.time(), tzinfo=tz)
    return start, end


async def today_stats(
    session: AsyncSession,
    user_id: int,
    tz_name: str = "Europe/Moscow",
) -> tuple[int, int, Decimal]:
    """Возвращает (duration_min, records_count, total_amount) за сегодня."""
    today = user_tz_now(tz_name).date()
    start, end = day_start_end(today, tz_name)
    result = await session.execute(
        select(
            func.coalesce(func.sum(TimeSession.duration_min), 0),
            func.count(TimeSession.id),
            func.coalesce(func.sum(TimeSession.amount), 0),
        ).where(
            TimeSession.user_id == user_id,
            TimeSession.ended_at.isnot(None),
            TimeSession.started_at >= start,
            TimeSession.started_at <= end,
        )
    )
    row = result.one()
    return int(row[0]), int(row[1]), Decimal(str(row[2]))


async def week_stats(
    session: AsyncSession,
    user_id: int,
    tz_name: str = "Europe/Moscow",
) -> tuple[int, Decimal]:
    """Возвращает (duration_min, total_amount) за текущую неделю."""
    now = user_tz_now(tz_name)
    week_ago = now - timedelta(days=7)
    result = await session.execute(
        select(
            func.coalesce(func.sum(TimeSession.duration_min), 0),
            func.coalesce(func.sum(TimeSession.amount), 0),
        ).where(
            TimeSession.user_id == user_id,
            TimeSession.ended_at.isnot(None),
            TimeSession.started_at >= week_ago,
            TimeSession.started_at <= now,
        )
    )
    row = result.one()
    return int(row[0]), Decimal(str(row[1]))


async def month_stats(
    session: AsyncSession,
    user_id: int,
    year: int,
    month: int,
    tz_name: str = "Europe/Moscow",
) -> tuple[int, Decimal, int, float]:
    """Возвращает (duration_min, total_amount, working_days_count, avg_min_per_day)."""
    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    start = datetime(year, month, 1, tzinfo=tz)
    if month == 12:
        end = datetime(year + 1, 1, 1, tzinfo=tz) - timedelta(seconds=1)
    else:
        end = datetime(year, month + 1, 1, tzinfo=tz) - timedelta(seconds=1)

    result = await session.execute(
        select(
            func.coalesce(func.sum(TimeSession.duration_min), 0),
            func.coalesce(func.sum(TimeSession.amount), 0),
        ).where(
            TimeSession.user_id == user_id,
            TimeSession.ended_at.isnot(None),
            TimeSession.started_at >= start,
            TimeSession.started_at <= end,
        )
    )
    row = result.one()
    total_min = int(row[0])
    total_amount = Decimal(str(row[1]))

    # рабочие дни — дни с хотя бы одной записью
    subq = (
        select(func.date(TimeSession.started_at))
        .where(
            TimeSession.user_id == user_id,
            TimeSession.ended_at.isnot(None),
            TimeSession.started_at >= start,
            TimeSession.started_at <= end,
        )
        .distinct()
    )
    days_result = await session.execute(subq)
    working_days = len(days_result.all())
    avg_per_day = (total_min / working_days) if working_days else 0.0

    return total_min, total_amount, working_days, avg_per_day


async def stats_by_projects(
    session: AsyncSession,
    user_id: int,
    year: int,
    month: int,
    tz_name: str = "Europe/Moscow",
):
    """Список (project_name, duration_min, amount) за месяц."""
    from db.models import Project, Task

    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    start = datetime(year, month, 1, tzinfo=tz)
    if month == 12:
        end = datetime(year + 1, 1, 1, tzinfo=tz) - timedelta(seconds=1)
    else:
        end = datetime(year, month + 1, 1, tzinfo=tz) - timedelta(seconds=1)

    # JOIN time_sessions -> tasks -> projects, filter user_id, sum
    q = (
        select(
            Project.name,
            func.coalesce(func.sum(TimeSession.duration_min), 0).label("mins"),
            func.coalesce(func.sum(TimeSession.amount), 0).label("amount"),
        )
        .join(Task, Task.project_id == Project.id)
        .join(TimeSession, TimeSession.task_id == Task.id)
        .where(
            Project.user_id == user_id,
            TimeSession.ended_at.isnot(None),
            TimeSession.started_at >= start,
            TimeSession.started_at <= end,
        )
        .group_by(Project.id, Project.name)
    )
    result = await session.execute(q)
    return [(row.name, int(row.mins), Decimal(str(row.amount))) for row in result.all()]


def format_duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    if h:
        return f"{h}ч {m}м"
    return f"{m}м"


def format_money(amount: Decimal) -> str:
    return f"{amount:,.0f} ₽".replace(",", " ")
