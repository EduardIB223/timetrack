"""
APScheduler jobs: итог месяца (1-го числа), напоминания.
Подключается в main.py.
"""
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)


def setup_scheduler(bot, session_factory) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()

    async def monthly_report():
        """1-го числа в 09:00 — отправить пользователям с notif monthly сводку за прошлый месяц и прикрепить Excel."""
        from datetime import datetime, timezone
        from decimal import Decimal
        import zoneinfo
        from db.repositories import user as user_repo
        from db.repositories import project as project_repo
        from db.repositories import task as task_repo
        from db.repositories import time_session as ts_repo
        from services.stats import month_stats, stats_by_projects
        from services.excel import build_report
        from aiogram.types import BufferedInputFile

        try:
            async with session_factory() as session:
                from db.models import User
                from sqlalchemy import select
                result = await session.execute(select(User).where(User.status == "active"))
                users = list(result.scalars().all())
                await session.commit()
            now = datetime.now()
            if now.month == 1:
                prev_year, prev_month = now.year - 1, 12
            else:
                prev_year, prev_month = now.year, now.month - 1
            for u in users:
                if not u.notif_enabled("monthly"):
                    continue
                try:
                    async with session_factory() as session:
                        total_min, total_amount, work_days, avg_day = await month_stats(
                            session, u.id, prev_year, prev_month, u.timezone
                        )
                        by_proj = await stats_by_projects(
                            session, u.id, prev_year, prev_month, u.timezone
                        )
                        sessions = await ts_repo.list_by_user(session, u.id)
                        await session.commit()
                    try:
                        tz = zoneinfo.ZoneInfo(u.timezone)
                    except Exception:
                        tz = timezone.utc
                    start = datetime(prev_year, prev_month, 1, tzinfo=tz)
                    end = (
                        datetime(prev_year, prev_month + 1, 1, tzinfo=tz)
                        if prev_month != 12
                        else datetime(prev_year + 1, 1, 1, tzinfo=tz)
                    )
                    month_sessions = [
                        s for s in sessions
                        if s.started_at and s.ended_at and start <= s.started_at < end
                    ]
                    details = []
                    for s in month_sessions:
                        async with session_factory() as session:
                            task = await task_repo.get_by_id(session, s.task_id)
                            project = await project_repo.get_by_id(session, task.project_id) if task else None
                            await session.commit()
                        details.append((
                            s.started_at,
                            project.name if project else "—",
                            task.name if task else "—",
                            s.ended_at,
                            s.duration_min or 0,
                            s.amount or 0,
                            "ручной" if s.is_manual else "авто",
                        ))
                    tasks_summary = []
                    async with session_factory() as session:
                        projects = await project_repo.list_by_user(session, u.id, None)
                        for proj in projects:
                            tasks = await task_repo.list_by_project(session, proj.id)
                            for t in tasks:
                                sessions_t = await ts_repo.list_by_task(session, t.id)
                                spent_min = sum(s.duration_min or 0 for s in sessions_t)
                                spent_hr = round(spent_min / 60, 2)
                                quota_hr = float(t.hour_quota) if t.hour_quota else None
                                deadline_str = t.deadline.strftime("%d.%m.%Y") if t.deadline else "—"
                                completed_str = t.completed_at.strftime("%d.%m.%Y") if t.completed_at else "—"
                                if t.completed_at and t.deadline:
                                    cd = t.completed_at.date() if hasattr(t.completed_at, "date") else t.completed_at
                                    assessment = "раньше срока" if cd < t.deadline else ("задержка" if cd > t.deadline else "в срок")
                                else:
                                    assessment = "—"
                                tasks_summary.append((proj.name, t.name, t.status, quota_hr or "", spent_hr, deadline_str, completed_str, assessment))
                        await session.commit()
                    buf = build_report(
                        user_name=u.full_name,
                        rate_per_hour=u.rate_per_hour or Decimal(0),
                        month=prev_month,
                        year=prev_year,
                        total_minutes=total_min,
                        total_amount=total_amount,
                        working_days=work_days,
                        avg_min_per_day=avg_day,
                        by_projects=by_proj,
                        details=details,
                        tasks_summary=tasks_summary,
                    )
                    filename = f"report_{u.username or u.id}_{prev_year}_{prev_month:02d}.xlsx"
                    doc = BufferedInputFile(buf.read(), filename=filename)
                    await bot.send_message(
                        u.id,
                        "📊 Итог месяца: отчёт за прошлый месяц во вложении.",
                    )
                    await bot.send_document(u.id, document=doc)
                except Exception as e:
                    logger.warning("monthly_report send to %s: %s", u.id, e)
        except Exception as e:
            logger.exception("monthly_report: %s", e)

    async def daily_reminders():
        """Напоминание начать работу — в настраиваемое время (daily_reminder_at, формат HH:MM). Запуск каждый час в :00."""
        try:
            from datetime import datetime
            from sqlalchemy import select
            from db.models import User
            now = datetime.now()
            async with session_factory() as session:
                result = await session.execute(select(User).where(User.status == "active"))
                users = list(result.scalars().all())
                await session.commit()
            for u in users:
                if not u.notif_enabled("daily") or not u.daily_reminder_at:
                    continue
                at = (u.daily_reminder_at or "").strip()
                try:
                    h, m = at.split(":", 1)
                    if int(h) == now.hour and int(m) == now.minute:
                        pass
                    else:
                        continue
                except (ValueError, IndexError):
                    continue
                    try:
                        await bot.send_message(u.id, "📅 Не забудьте начать трекинг сегодня!")
                    except Exception as e:
                        logger.warning("daily_reminder send to %s: %s", u.id, e)
        except Exception as e:
            logger.exception("daily_reminders: %s", e)

    scheduler.add_job(monthly_report, CronTrigger(day=1, hour=9, minute=0), id="monthly_report")
    scheduler.add_job(daily_reminders, CronTrigger(minute=0), id="daily_reminders")
    return scheduler
