"""User repository — CRUD and lookups"""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import User, UserRole, UserStatus


async def get_by_id(session: AsyncSession, user_id: int) -> User | None:
    result = await session.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def get_by_username(session: AsyncSession, username: str) -> User | None:
    # username может приходить с @ или без
    name = username.lstrip("@").lower()
    result = await session.execute(
        select(User).where(User.username.ilike(name))
    )
    return result.scalar_one_or_none()


async def create(
    session: AsyncSession,
    user_id: int,
    full_name: str,
    email: str,
    username: str | None = None,
) -> User:
    user = User(
        id=user_id,
        username=username,
        full_name=full_name,
        email=email,
        role=UserRole.user.value,
        status=UserStatus.pending.value,
    )
    session.add(user)
    await session.flush()
    return user


async def set_approved(
    session: AsyncSession,
    user_id: int,
    rate_per_hour: Decimal | int,
) -> User:
    user = await get_by_id(session, user_id)
    if not user:
        raise ValueError("User not found")
    user.status = UserStatus.active.value
    user.rate_per_hour = Decimal(str(rate_per_hour))
    await session.flush()
    return user


async def set_rejected(session: AsyncSession, user_id: int, reason: str | None = None) -> User:
    user = await get_by_id(session, user_id)
    if not user:
        raise ValueError("User not found")
    user.status = UserStatus.rejected.value
    await session.flush()
    return user


async def set_blocked(session: AsyncSession, user_id: int, blocked: bool) -> User:
    user = await get_by_id(session, user_id)
    if not user:
        raise ValueError("User not found")
    user.status = UserStatus.blocked.value if blocked else UserStatus.active.value
    await session.flush()
    return user


async def set_rate(session: AsyncSession, user_id: int, rate_per_hour: Decimal) -> User:
    user = await get_by_id(session, user_id)
    if not user:
        raise ValueError("User not found")
    user.rate_per_hour = rate_per_hour
    await session.flush()
    return user


async def set_role(session: AsyncSession, user_id: int, role: UserRole) -> User:
    user = await get_by_id(session, user_id)
    if not user:
        raise ValueError("User not found")
    user.role = role.value
    await session.flush()
    return user


async def update_notif_settings(
    session: AsyncSession,
    user_id: int,
    notif_settings: dict,
) -> User:
    user = await get_by_id(session, user_id)
    if not user:
        raise ValueError("User not found")
    user.notif_settings = notif_settings
    await session.flush()
    return user


async def update_timezone(session: AsyncSession, user_id: int, timezone: str) -> User:
    user = await get_by_id(session, user_id)
    if not user:
        raise ValueError("User not found")
    user.timezone = timezone
    await session.flush()
    return user


async def update_daily_reminder_at(session: AsyncSession, user_id: int, at: str | None) -> User:
    """at в формате HH:MM или None чтобы выключить."""
    user = await get_by_id(session, user_id)
    if not user:
        raise ValueError("User not found")
    user.daily_reminder_at = at
    await session.flush()
    return user


async def list_pending(session: AsyncSession):
    result = await session.execute(
        select(User).where(User.status == UserStatus.pending.value).order_by(User.created_at)
    )
    return list(result.scalars().all())


async def list_active(session: AsyncSession):
    result = await session.execute(
        select(User).where(User.status == UserStatus.active.value).order_by(User.full_name)
    )
    return list(result.scalars().all())


async def list_admins(session: AsyncSession):
    result = await session.execute(
        select(User).where(
            User.role.in_([UserRole.admin.value, UserRole.superadmin.value])
        ).order_by(User.role.desc(), User.full_name)
    )
    return list(result.scalars().all())


async def list_all_for_admin(session: AsyncSession):
    result = await session.execute(
        select(User).order_by(User.status, User.full_name)
    )
    return list(result.scalars().all())
