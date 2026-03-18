"""SQLAlchemy ORM models — users, projects, tasks, time_sessions"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import Enum as PyEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class UserRole(str, PyEnum):
    user = "user"
    admin = "admin"
    superadmin = "superadmin"


class UserStatus(str, PyEnum):
    pending = "pending"
    active = "active"
    blocked = "blocked"
    rejected = "rejected"


class ProjectStatus(str, PyEnum):
    active = "active"
    completed = "completed"
    archived = "archived"


class TaskStatus(str, PyEnum):
    open = "open"
    in_progress = "in_progress"
    done = "done"
    needs_review = "needs_review"
    needs_testing = "needs_testing"
    needs_clarification = "needs_clarification"
    blocked = "blocked"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)  # Telegram user_id (int64)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    full_name: Mapped[str] = mapped_column(String(128))
    email: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(
        String(20), default=UserRole.user.value, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), default=UserStatus.pending.value, nullable=False
    )
    rate_per_hour: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True
    )
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Moscow")
    notif_settings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    daily_reminder_at: Mapped[str | None] = mapped_column(String(5), nullable=True)  # "09:00"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.utcnow()
    )

    projects: Mapped[list["Project"]] = relationship(
        "Project", back_populates="user", cascade="all, delete-orphan"
    )
    time_sessions: Mapped[list["TimeSession"]] = relationship(
        "TimeSession", back_populates="user", cascade="all, delete-orphan"
    )

    def notif_enabled(self, key: str) -> bool:
        if not self.notif_settings:
            return False
        return bool(self.notif_settings.get(key, False))


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(128))
    hour_quota: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default=ProjectStatus.active.value, nullable=False
    )
    month_year: Mapped[str] = mapped_column(String(7))  # 2026-03
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.utcnow()
    )

    user: Mapped["User"] = relationship("User", back_populates="projects")
    tasks: Mapped[list["Task"]] = relationship(
        "Task", back_populates="project", cascade="all, delete-orphan"
    )


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(200))
    hour_quota: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default=TaskStatus.open.value, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.utcnow()
    )

    project: Mapped["Project"] = relationship("Project", back_populates="tasks")
    time_sessions: Mapped[list["TimeSession"]] = relationship(
        "TimeSession", back_populates="task", cascade="all, delete-orphan"
    )


class TimeSession(Base):
    __tablename__ = "time_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    rate_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)

    user: Mapped["User"] = relationship("User", back_populates="time_sessions")
    task: Mapped["Task"] = relationship("Task", back_populates="time_sessions")


# Индекс для быстрого поиска активной сессии
Index(
    "ix_time_sessions_user_active",
    TimeSession.user_id,
    postgresql_where=TimeSession.ended_at.is_(None),
)
