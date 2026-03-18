"""Task repository"""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Task, TaskStatus


async def get_by_id(session: AsyncSession, task_id: UUID) -> Task | None:
    result = await session.execute(select(Task).where(Task.id == task_id))
    return result.scalar_one_or_none()


async def list_by_project(session: AsyncSession, project_id: UUID) -> list[Task]:
    result = await session.execute(
        select(Task).where(Task.project_id == project_id).order_by(Task.created_at)
    )
    return list(result.scalars().all())


async def create(
    session: AsyncSession,
    project_id: UUID,
    name: str,
    hour_quota: Decimal | None = None,
    deadline: date | None = None,
) -> Task:
    task = Task(
        project_id=project_id,
        name=name.strip(),
        hour_quota=hour_quota,
        deadline=deadline,
        status=TaskStatus.open.value,
    )
    session.add(task)
    await session.flush()
    return task


async def update(
    session: AsyncSession,
    task_id: UUID,
    name: str | None = None,
    hour_quota: Decimal | None = None,
    deadline: date | None = None,
) -> Task:
    task = await get_by_id(session, task_id)
    if not task:
        raise ValueError("Task not found")
    if name is not None:
        task.name = name.strip()
    if hour_quota is not None:
        task.hour_quota = hour_quota
    if deadline is not None:
        task.deadline = deadline
    await session.flush()
    return task


async def delete(session: AsyncSession, task_id: UUID) -> None:
    task = await get_by_id(session, task_id)
    if task:
        await session.delete(task)
        await session.flush()


async def set_status(
    session: AsyncSession,
    task_id: UUID,
    status: TaskStatus,
    completed_at: datetime | None = None,
) -> Task:
    task = await get_by_id(session, task_id)
    if not task:
        raise ValueError("Task not found")
    task.status = status.value
    task.completed_at = completed_at
    await session.flush()
    return task
