"""Project repository"""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Project, ProjectStatus


def _month_year(d: date | None = None) -> str:
    d = d or date.today()
    return d.strftime("%Y-%m")


async def get_by_id(session: AsyncSession, project_id: UUID) -> Project | None:
    result = await session.execute(select(Project).where(Project.id == project_id))
    return result.scalar_one_or_none()


async def list_by_user(
    session: AsyncSession,
    user_id: int,
    month_year: str | None = None,
) -> list[Project]:
    q = select(Project).where(Project.user_id == user_id)
    if month_year:
        q = q.where(Project.month_year == month_year)
    q = q.order_by(Project.created_at.desc())
    result = await session.execute(q)
    return list(result.scalars().all())


async def create(
    session: AsyncSession,
    user_id: int,
    name: str,
    hour_quota: Decimal | None = None,
    deadline: date | None = None,
) -> Project:
    project = Project(
        user_id=user_id,
        name=name.strip(),
        hour_quota=hour_quota,
        deadline=deadline,
        status=ProjectStatus.active.value,
        month_year=_month_year(deadline or date.today()),
    )
    session.add(project)
    await session.flush()
    return project


async def update(
    session: AsyncSession,
    project_id: UUID,
    name: str | None = None,
    hour_quota: Decimal | None = None,
    deadline: date | None = None,
) -> Project:
    project = await get_by_id(session, project_id)
    if not project:
        raise ValueError("Project not found")
    if name is not None:
        project.name = name.strip()
    if hour_quota is not None:
        project.hour_quota = hour_quota
    if deadline is not None:
        project.deadline = deadline
        project.month_year = _month_year(deadline)
    await session.flush()
    return project


async def delete(session: AsyncSession, project_id: UUID) -> None:
    project = await get_by_id(session, project_id)
    if project:
        await session.delete(project)
        await session.flush()


async def set_status(
    session: AsyncSession,
    project_id: UUID,
    status: ProjectStatus,
) -> Project:
    project = await get_by_id(session, project_id)
    if not project:
        raise ValueError("Project not found")
    project.status = status.value
    await session.flush()
    return project
