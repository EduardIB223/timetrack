"""Логика уведомлений: проверки дедлайнов, раннее завершение, итог месяца"""
from datetime import date, datetime
from decimal import Decimal

from db.models import User


def should_notify_deadline_expired(user: User, task_deadline: date) -> bool:
    return user.notif_enabled("deadline") and task_deadline and date.today() > task_deadline


def should_notify_task_early(user: User, task_deadline: date, completed_at: datetime) -> bool:
    if not user.notif_enabled("early"):
        return False
    if not task_deadline:
        return False
    return completed_at.date() < task_deadline


def should_notify_project_early(user: User) -> bool:
    return user.notif_enabled("early")


def should_notify_monthly(user: User) -> bool:
    return user.notif_enabled("monthly")


def should_notify_daily_reminder(user: User, now: datetime) -> bool:
    if not user.notif_enabled("daily"):
        return False
    at = user.daily_reminder_at  # "09:00"
    if not at:
        return False
    try:
        h, m = map(int, at.split(":"))
        return now.hour == h and now.minute == m
    except Exception:
        return False
