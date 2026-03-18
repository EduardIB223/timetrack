""" 🛡️ Панель администратора: заявки, пользователи, ставки, блок, админы """
from pathlib import Path
from decimal import Decimal

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.filters import IsActive, IsAdmin, IsSuperAdmin
from bot.keyboards.inline import (
    admin_all_users_keyboard,
    admin_approve_reject,
    admin_import_confirm_keyboard,
    admin_import_users_keyboard,
    admin_manage_admins,
    admin_panel_inline,
    admin_pending_users,
    admin_tasks_stats_users_keyboard,
    admin_user_actions,
    go_main_menu,
    main_menu_inline,
)
from bot.states.states import AdminActions
from db.models import User
from db.repositories import project as project_repo
from db.repositories import task as task_repo
from db.repositories import time_session as ts_repo
from db.repositories import user as user_repo
from services.md_import import parse_md_import

router = Router(name="admin")


def _is_admin(user: User | None) -> bool:
    return bool(user and user.role in ("admin", "superadmin"))


def _is_superadmin(user: User | None) -> bool:
    return bool(user and user.role == "superadmin")


@router.message(IsActive(), IsAdmin(), F.text == "🛡️ Панель администратора")
async def admin_panel(message: Message, user: User):
    await message.answer(
        "Панель администратора",
        reply_markup=admin_panel_inline(is_superadmin=user.role == "superadmin"),
    )


@router.callback_query(F.data == "menu_admin")
async def cb_admin_panel(callback: CallbackQuery, user: User | None = None):
    if not user or user.status != "active" or user.role not in ("admin", "superadmin"):
        await callback.answer("Нет доступа")
        return
    await callback.message.edit_text(
        "Панель администратора",
        reply_markup=admin_panel_inline(is_superadmin=user.role == "superadmin"),
    )
    await callback.answer()


async def _admin_stats_all_text(session_factory):
    """Сводная статистика по всем пользователям за текущий месяц."""
    from datetime import datetime
    from sqlalchemy import select, func
    from db.models import User as U, TimeSession
    if not session_factory:
        return None
    now = datetime.now()
    async with session_factory() as session:
        r = await session.execute(select(func.count(U.id)).where(U.status == "active"))
        active_count = r.scalar() or 0
        start = datetime(now.year, now.month, 1)
        if now.month == 12:
            end = datetime(now.year + 1, 1, 1)
        else:
            end = datetime(now.year, now.month + 1, 1)
        r2 = await session.execute(
            select(
                func.coalesce(func.sum(TimeSession.duration_min), 0),
                func.coalesce(func.sum(TimeSession.amount), 0),
            ).where(
                TimeSession.ended_at.isnot(None),
                TimeSession.started_at >= start,
                TimeSession.started_at < end,
            )
        )
        row = r2.one()
        total_min, total_amount = int(row[0]), float(row[1] or 0)
        await session.commit()
    from services.stats import format_duration, format_money
    from decimal import Decimal
    return (
        f"📊 Статистика (все) — {now.strftime('%B %Y')}\n\n"
        f"Активных пользователей: {active_count}\n"
        f"Часов за месяц: {format_duration(total_min)}\n"
        f"Сумма за месяц: {format_money(Decimal(str(total_amount)))}"
    )


@router.message(IsActive(), IsAdmin(), F.text == "📊 Статистика (все)")
async def admin_stats_all(message: Message, user: User, session_factory):
    text = await _admin_stats_all_text(session_factory)
    if text is None:
        await message.answer("Ошибка конфигурации.")
        return
    await message.answer(text)


@router.callback_query(F.data == "admin_stats_all")
async def cb_admin_stats_all(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    text = await _admin_stats_all_text(session_factory)
    if text is None:
        await callback.answer("Ошибка конфигурации.")
        return
    await callback.message.edit_text(text)
    await callback.answer()


@router.message(IsActive(), IsAdmin(), F.text == "📥 Экспорт отчётов")
async def admin_export_reports(message: Message, user: User, session_factory):
    await _admin_export_reports_send(message, session_factory, is_callback=False)


async def _admin_export_reports_send(target, session_factory, is_callback: bool):
    if not session_factory:
        if is_callback:
            await target.answer("Ошибка конфигурации.")
        else:
            await target.answer("Ошибка конфигурации.")
        return
    async with session_factory() as session:
        users = await user_repo.list_active(session)
        await session.commit()
    if not users:
        msg = target.message if is_callback else target
        await msg.answer("Нет активных пользователей.")
        if is_callback:
            await target.answer()
        return
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    for u in users:
        builder.row(
            InlineKeyboardButton(
                text=f"📥 {u.full_name}",
                callback_data=f"admin_export:{u.id}",
            ),
        )
    msg = target.message if is_callback else target
    await msg.answer(
        "Выберите пользователя для выгрузки Excel-отчёта за текущий месяц:",
        reply_markup=builder.as_markup(),
    )
    if is_callback:
        await target.answer()


@router.callback_query(F.data == "admin_export_reports")
async def cb_admin_export_reports(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    await _admin_export_reports_send(callback, session_factory, is_callback=True)


@router.callback_query(F.data.startswith("admin_export:"))
async def admin_export_user(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    from datetime import datetime, timezone
    from decimal import Decimal
    from services.stats import month_stats, stats_by_projects
    from services.excel import build_report
    from aiogram.types import BufferedInputFile
    from db.repositories import project as project_repo
    from db.repositories import task as task_repo
    from db.repositories import time_session as ts_repo
    async with session_factory() as session:
        target = await user_repo.get_by_id(session, uid)
        if not target:
            await callback.answer("Пользователь не найден")
            return
        now = datetime.now()
        total_min, total_amount, work_days, avg_day = await month_stats(
            session, uid, now.year, now.month, target.timezone
        )
        by_proj = await stats_by_projects(
            session, uid, now.year, now.month, target.timezone
        )
        sessions = await ts_repo.list_by_user(session, uid)
        await session.commit()
    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(target.timezone)
    except Exception:
        tz = timezone.utc
    start = datetime(now.year, now.month, 1, tzinfo=tz)
    end = datetime(now.year, now.month + 1, 1, tzinfo=tz) if now.month != 12 else datetime(now.year + 1, 1, 1, tzinfo=tz)
    month_sessions = [s for s in sessions if s.started_at and s.ended_at and start <= s.started_at < end]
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
        projects = await project_repo.list_by_user(session, uid, None)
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
        user_name=target.full_name,
        rate_per_hour=target.rate_per_hour or Decimal(0),
        month=now.month,
        year=now.year,
        total_minutes=total_min,
        total_amount=total_amount,
        working_days=work_days,
        avg_min_per_day=avg_day,
        by_projects=by_proj,
        details=details,
        tasks_summary=tasks_summary,
    )
    filename = f"report_{target.username or uid}_{now.year}_{now.month:02d}.xlsx"
    doc = BufferedInputFile(buf.read(), filename=filename)
    await callback.message.answer_document(document=doc)
    await callback.answer("Отчёт отправлен.")


@router.message(IsActive(), IsAdmin(), F.text == "← Главное меню")
async def admin_back_to_menu(message: Message, user: User, session_factory=None):
    from bot.handlers.start import _main_menu_text
    is_admin = user.role in ("admin", "superadmin")
    text = await _main_menu_text(user, session_factory)
    await message.answer(text, reply_markup=main_menu_inline(is_admin=is_admin))


async def _count_blocked(session_factory):
    from sqlalchemy import select
    from db.models import User
    async with session_factory() as session:
        r = await session.execute(select(User).where(User.status == "blocked"))
        return len(r.scalars().all())


@router.message(IsActive(), IsAdmin(), F.text == "👥 Управление пользователями")
async def admin_users(message: Message, user: User, session_factory):
    if not session_factory:
        await message.answer("Ошибка конфигурации.")
        return
    async with session_factory() as session:
        pending = await user_repo.list_pending(session)
        active = await user_repo.list_active(session)
        await session.commit()
    blocked_count = await _count_blocked(session_factory)
    pending_count = len(pending)
    active_count = len(active)
    text = (
        f"Ожидают одобрения: {pending_count}\n"
        f"Активных: {active_count}\n"
        f"Заблокированных: {blocked_count}"
    )
    await message.answer(
        text,
        reply_markup=admin_panel_inline(is_superadmin=user.role == "superadmin"),
    )


@router.callback_query(F.data == "admin_all_users")
async def admin_all_users_list(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        users = await user_repo.list_all_for_admin(session)
        await session.commit()
    await callback.message.edit_text(
        "👥 Все пользователи:",
        reply_markup=admin_all_users_keyboard(users),
    )
    await callback.answer()


@router.callback_query(F.data == "admin_back")
@router.callback_query(F.data == "admin_users_list")
async def admin_back_to_users(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        pending = await user_repo.list_pending(session)
        active = await user_repo.list_active(session)
        await session.commit()
    blocked_count = await _count_blocked(session_factory)
    text = (
        f"Панель администратора\n\n"
        f"Ожидают одобрения: {len(pending)}\n"
        f"Активных: {len(active)}\n"
        f"Заблокированных: {blocked_count}"
    )
    await callback.message.edit_text(text, reply_markup=admin_panel_inline(is_superadmin=user.role == "superadmin"))
    await callback.answer()


@router.callback_query(F.data == "admin_pending")
async def admin_pending_list(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        pending = await user_repo.list_pending(session)
        await session.commit()
    if not pending:
        await callback.message.edit_text("Нет новых заявок.")
        await callback.answer()
        return
    await callback.message.edit_text(
        "⏳ Новые заявки:",
        reply_markup=admin_pending_users(pending),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_user:"))
async def admin_user_card(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        target = await user_repo.get_by_id(session, uid)
        await session.commit()
    if not target:
        await callback.answer("Пользователь не найден")
        return
    if target.status == "pending":
        await callback.message.edit_text(
            f"👤 {target.full_name}\n"
            f"📧 {target.email}\n"
            f"🆔 TG: @{target.username or target.id}\n"
            f"📅 Зарегистрирован: {target.created_at.strftime('%d.%m.%Y %H:%M')}",
            reply_markup=admin_approve_reject(uid),
        )
    else:
        rate_str = f"{target.rate_per_hour:,.0f} ₽/ч".replace(",", " ") if target.rate_per_hour else "—"
        await callback.message.edit_text(
            f"👤 {target.full_name}\n"
            f"📧 {target.email}\n"
            f"💰 Ставка: {rate_str}\n"
            f"🔘 Статус: {target.status.upper()}",
            reply_markup=admin_user_actions(uid, is_blocked=(target.status == "blocked")),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_unblock:"))
async def admin_unblock(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        target = await user_repo.get_by_id(session, uid)
        if not target:
            await callback.answer("Не найден")
            return
        await user_repo.set_blocked(session, uid, False)
        await session.commit()
    try:
        await callback.bot.send_message(uid, "✅ Ваш аккаунт разблокирован.")
    except Exception:
        pass
    await callback.message.edit_text(f"Пользователь {target.full_name} разблокирован.")
    await callback.answer()


@router.callback_query(F.data.startswith("admin_approve:"))
async def admin_approve(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    await state.update_data(admin_pending_user_id=uid)
    await state.set_state(AdminActions.set_rate)
    await callback.message.edit_text(
        f"Пользователь (id={uid}) одобрен. Введите почасовую ставку (₽/ч):"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_set_rate:"))
async def admin_set_rate_existing(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    await state.update_data(admin_set_rate_user_id=uid)
    await state.set_state(AdminActions.set_rate)
    await callback.message.answer("Введите новую почасовую ставку (₽/ч):")
    await callback.answer()


@router.message(AdminActions.set_rate, F.text)
async def admin_set_rate_input(message: Message, state: FSMContext, session_factory):
    try:
        rate = Decimal((message.text or "").strip().replace(",", "."))
        if rate <= 0:
            raise ValueError("negative")
    except Exception:
        await message.answer("Введите число (ставка в ₽/час).")
        return
    data = await state.get_data()
    uid = data.get("admin_pending_user_id")
    uid_existing = data.get("admin_set_rate_user_id")
    if not session_factory:
        await message.answer("Ошибка конфигурации.")
        await state.clear()
        return
    if uid:
        async with session_factory() as session:
            target = await user_repo.set_approved(session, uid, rate)
            await session.commit()
        await state.clear()
        try:
            await message.bot.send_message(
                uid,
                f"🎉 Ваш аккаунт активирован!\n\nВаша ставка: {rate:,.0f} ₽/час\n\nДобро пожаловать в систему!\n\n"
                "Нажмите кнопку ниже или отправьте /start для продолжения работы.",
                reply_markup=go_main_menu(),
            )
        except Exception:
            pass
        await message.answer(f"Пользователь {target.full_name} одобрен, ставка {rate} ₽/ч.")
        return
    if uid_existing:
        async with session_factory() as session:
            target = await user_repo.set_rate(session, uid_existing, rate)
            await session.commit()
        await state.clear()
        await message.answer(f"Ставка пользователя {target.full_name} изменена на {rate} ₽/ч.")
        return
    await state.clear()
    await message.answer("Сессия истекла.")


@router.callback_query(F.data.startswith("admin_block:"))
async def admin_block_confirm(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    if uid == user.id:
        await callback.answer("Нельзя заблокировать себя.")
        return
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        target = await user_repo.get_by_id(session, uid)
        if not target:
            await callback.answer("Пользователь не найден")
            return
        if target.role == "superadmin":
            await callback.answer("Нельзя заблокировать суперадмина.")
            return
        await session.commit()
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Да, заблокировать", callback_data=f"admin_block_yes:{uid}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"admin_user:{uid}"),
    )
    await callback.message.edit_text(
        f"Заблокировать пользователя {target.full_name}?",
        reply_markup=builder.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_block_yes:"))
async def admin_block_yes(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        target = await user_repo.get_by_id(session, uid)
        if not target:
            await callback.answer("Не найден")
            return
        await user_repo.set_blocked(session, uid, True)
        await session.commit()
    try:
        await callback.bot.send_message(uid, "❌ Ваш аккаунт заблокирован администратором.")
    except Exception:
        pass
    await callback.message.edit_text(f"Пользователь {target.full_name} заблокирован.")
    await callback.answer()


@router.callback_query(F.data.startswith("admin_reject:"))
async def admin_reject(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    await state.update_data(admin_reject_user_id=uid)
    await state.set_state(AdminActions.reject_reason)
    await callback.message.edit_text("Введите причину отклонения (или «—» чтобы пропустить):")
    await callback.answer()


@router.message(AdminActions.reject_reason, F.text)
async def admin_reject_reason(message: Message, state: FSMContext, session_factory):
    reason = (message.text or "").strip() or "Не указана"
    data = await state.get_data()
    uid = data.get("admin_reject_user_id")
    if not uid:
        await state.clear()
        return
    if not session_factory:
        await state.clear()
        return
    async with session_factory() as session:
        await user_repo.set_rejected(session, uid)
        await session.commit()
    await state.clear()
    try:
        from config.settings import get_settings
        cfg = get_settings()
        await message.bot.send_message(
            uid,
            f"❌ К сожалению, ваша заявка была отклонена.\n\nПричина: {reason}\n\n"
            f"Если это ошибка — обратитесь в поддержку: {cfg.SUPPORT_USERNAME}",
        )
    except Exception:
        pass
    await message.answer("Заявка отклонена, пользователь уведомлён.")


@router.callback_query(F.data.startswith("admin_stats:"))
async def admin_view_user_stats(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    uid = int(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    from services.stats import (
        format_duration,
        format_money,
        month_stats,
        stats_by_projects,
        today_stats,
        week_stats,
    )
    from datetime import date, datetime
    async with session_factory() as session:
        target = await user_repo.get_by_id(session, uid)
        if not target:
            await callback.answer("Пользователь не найден")
            return
        t_min, t_count, t_sum = await today_stats(session, uid, target.timezone)
        w_min, w_sum = await week_stats(session, uid, target.timezone)
        now = datetime.now()
        m_min, m_sum, work_days, avg_day = await month_stats(
            session, uid, now.year, now.month, target.timezone
        )
        by_proj = await stats_by_projects(
            session, uid, now.year, now.month, target.timezone
        )
        await session.commit()
    rate_str = f"{target.rate_per_hour:,.0f} ₽/ч".replace(",", " ") if target.rate_per_hour else "—"
    month_names = {1: "янв", 2: "фев", 3: "мар", 4: "апр", 5: "май", 6: "июн",
                   7: "июл", 8: "авг", 9: "сен", 10: "окт", 11: "ноя", 12: "дек"}
    mn = month_names.get(now.month, str(now.month))
    text = (
        f"📊 Статистика: {target.full_name}\n"
        f"💰 Ставка: {rate_str}\n\n"
        f"Сегодня: {format_duration(t_min)} · {format_money(t_sum)}\n"
        f"Неделя: {format_duration(w_min)} · {format_money(w_sum)}\n"
        f"Месяц ({mn}): {format_duration(m_min)} · {format_money(m_sum)}\n"
        f"Рабочих дней: {work_days}, ср/день: {format_duration(int(avg_day))}\n\n"
        "По проектам:\n"
    )
    for name, mins, amt in by_proj:
        text += f"  {name}: {format_duration(mins)} · {format_money(amt)}\n"
    await callback.message.edit_text(text, reply_markup=admin_user_actions(uid, is_blocked=(target.status == "blocked")))
    await callback.answer()


async def _admin_manage_send(target, session_factory, is_callback: bool):
    if not session_factory:
        if is_callback:
            await target.answer("Ошибка конфигурации.")
        else:
            await target.answer("Ошибка конфигурации.")
        return
    async with session_factory() as session:
        admins = await user_repo.list_admins(session)
        await session.commit()
    SYSTEM_ADMIN_ID = 639968191  # Отображается как «Системный администратор»
    lines = ["Текущие администраторы:\n"]
    for a in admins:
        if a.id == SYSTEM_ADMIN_ID:
            lines.append("👑 Системный администратор")
        else:
            role = "👑" if a.role == "superadmin" else "🛡️"
            name_part = f"@{a.username}" if a.username else (a.full_name or f"id:{a.id}")
            lines.append(f"{role} {name_part}")
    msg = target.message if is_callback else target
    await msg.answer(
        "\n".join(lines),
        reply_markup=admin_manage_admins(admins),
    )
    if is_callback:
        await target.answer()


@router.message(IsActive(), IsSuperAdmin(), F.text == "🛡️ Управление админами")
async def admin_manage_list(message: Message, session_factory):
    await _admin_manage_send(message, session_factory, is_callback=False)


@router.callback_query(F.data == "admin_manage")
async def cb_admin_manage(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_superadmin(user):
        await callback.answer("Нет доступа")
        return
    await _admin_manage_send(callback, session_factory, is_callback=True)


@router.callback_query(F.data.startswith("admin_revoke_id:"))
async def admin_revoke_by_id(callback: CallbackQuery, user: User | None = None, session_factory=None):
    """Снять права администратора по ID (кнопка под каждым админом, кроме системного)."""
    if not _is_superadmin(user):
        await callback.answer("Нет доступа")
        return
    try:
        uid = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Ошибка")
        return
    SYSTEM_ADMIN_ID = 639968191
    if uid == SYSTEM_ADMIN_ID:
        await callback.answer("Системного администратора снять нельзя.")
        return
    if not session_factory:
        await callback.answer("Ошибка конфигурации")
        return
    from db.models import UserRole
    async with session_factory() as session:
        target = await user_repo.get_by_id(session, uid)
        if not target:
            await callback.answer("Пользователь не найден")
            return
        if target.role not in ("admin", "superadmin"):
            await callback.answer("Этот пользователь не администратор.")
            return
        await user_repo.set_role(session, uid, UserRole.user)
        await session.commit()
    try:
        await callback.bot.send_message(uid, "🛡️ С вас сняты права администратора в TimeTrack Bot.")
    except Exception:
        pass
    async with session_factory() as session:
        admins = await user_repo.list_admins(session)
        await session.commit()
    lines = ["Текущие администраторы:\n"]
    for a in admins:
        if a.id == SYSTEM_ADMIN_ID:
            lines.append("👑 Системный администратор")
        else:
            role = "👑" if a.role == "superadmin" else "🛡️"
            name_part = f"@{a.username}" if a.username else (a.full_name or f"id:{a.id}")
            lines.append(f"{role} {name_part}")
    from bot.keyboards.inline import admin_manage_admins
    await callback.message.edit_text("\n".join(lines), reply_markup=admin_manage_admins(admins))
    await callback.answer("Права сняты.")


@router.callback_query(F.data == "admin_remove_admin")
async def admin_remove_admin_start(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_superadmin(user):
        await callback.answer("Нет доступа")
        return
    await state.set_state(AdminActions.remove_admin)
    await callback.message.answer("Введите @username администратора, которого снять с прав:")
    await callback.answer()


@router.message(AdminActions.remove_admin, F.text)
async def admin_remove_admin_username(message: Message, state: FSMContext, session_factory):
    username = (message.text or "").strip().lstrip("@")
    if not username:
        await message.answer("Введите @username.")
        return
    if not session_factory:
        await state.clear()
        return
    from db.models import UserRole
    async with session_factory() as session:
        target = await user_repo.get_by_username(session, username)
        if not target:
            await message.answer("Пользователь с таким username не найден.")
            await state.clear()
            return
        if target.role == "superadmin":
            await message.answer("Снять суперадмина нельзя.")
            await state.clear()
            return
        if target.role != "admin":
            await message.answer("Этот пользователь не администратор.")
            await state.clear()
            return
        await user_repo.set_role(session, target.id, UserRole.user)
        await session.commit()
    await state.clear()
    try:
        await message.bot.send_message(
            target.id,
            "🛡️ С вас сняты права администратора в TimeTrack Bot.",
        )
    except Exception:
        pass
    await message.answer(f"Права администратора сняты с @{username}.")


@router.callback_query(F.data == "admin_add_admin")
async def admin_add_admin_start(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_superadmin(user):
        await callback.answer("Нет доступа")
        return
    await state.set_state(AdminActions.add_admin)
    await callback.message.answer("Введите @username пользователя для назначения администратором:")
    await callback.answer()


@router.message(AdminActions.add_admin, F.text)
async def admin_add_admin_username(message: Message, state: FSMContext, session_factory):
    username = (message.text or "").strip().lstrip("@")
    if not username:
        await message.answer("Введите @username.")
        return
    if not session_factory:
        await state.clear()
        return
    from db.models import UserRole
    async with session_factory() as session:
        target = await user_repo.get_by_username(session, username)
        if not target:
            await message.answer("Пользователь с таким username не найден в системе.")
            await state.clear()
            return
        if target.role in ("admin", "superadmin"):
            await message.answer("Этот пользователь уже администратор.")
            await state.clear()
            return
        await user_repo.set_role(session, target.id, UserRole.admin)
        await session.commit()
    await state.clear()
    try:
        await message.bot.send_message(
            target.id,
            "🛡️ Вам назначены права администратора в TimeTrack Bot.",
        )
    except Exception:
        pass
    await message.answer(f"Пользователь @{username} назначен администратором.")


@router.callback_query(F.data == "admin_add_superadmin")
async def admin_add_superadmin_start(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_superadmin(user):
        await callback.answer("Нет доступа")
        return
    await state.set_state(AdminActions.add_superadmin)
    await callback.message.answer("Введите @username пользователя или его Telegram ID (число).")
    await callback.answer()


@router.message(AdminActions.add_superadmin, F.text)
async def admin_add_superadmin_username(message: Message, state: FSMContext, session_factory):
    text = (message.text or "").strip()
    if not text:
        await message.answer("Введите @username или Telegram ID (число).")
        return
    if not session_factory:
        await state.clear()
        return
    from db.models import UserRole
    async with session_factory() as session:
        if text.isdigit():
            target = await user_repo.get_by_id(session, int(text))
        else:
            username = text.lstrip("@")
            target = await user_repo.get_by_username(session, username)
        if not target:
            await message.answer("Пользователь не найден в системе.")
            await state.clear()
            return
        if target.role == "superadmin":
            await message.answer("Этот пользователь уже суперадмин.")
            await state.clear()
            return
        await user_repo.set_role(session, target.id, UserRole.superadmin)
        await session.commit()
    await state.clear()
    try:
        await message.bot.send_message(
            target.id,
            "👑 Вам назначены права суперадмина в TimeTrack Bot.",
        )
    except Exception:
        pass
    label = f"@{target.username}" if target.username else str(target.id)
    await message.answer(f"Пользователь {label} назначен суперадмином.")


# Статистика по задачам (по пользователям, проектам, задачам)
@router.callback_query(F.data == "admin_tasks_stats")
async def admin_tasks_stats_list(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        users = await user_repo.list_active(session)
        await session.commit()
    if not users:
        await callback.message.edit_text("Нет активных пользователей.", reply_markup=admin_panel_inline(is_superadmin=user.role == "superadmin" if user else False))
        await callback.answer()
        return
    await callback.message.edit_text(
        "Выберите пользователя для просмотра статистики по проектам и задачам:",
        reply_markup=admin_tasks_stats_users_keyboard(users),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_tasks_user:"))
async def admin_tasks_stats_user(callback: CallbackQuery, user: User | None = None, session_factory=None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    try:
        target_id = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        await callback.answer("Ошибка")
        return
    if not session_factory:
        await callback.answer("Ошибка")
        return
    from services.stats import format_duration
    async with session_factory() as session:
        target = await user_repo.get_by_id(session, target_id)
        if not target:
            await callback.message.edit_text("Пользователь не найден.", reply_markup=admin_panel_inline(is_superadmin=user.role == "superadmin" if user else False))
            await callback.answer()
            return
        projects = await project_repo.list_by_user(session, target_id, None)
        lines = [f"📋 {target.full_name} (@{target.username or target_id})\n"]
        for proj in projects:
            tasks = await task_repo.list_by_project(session, proj.id)
            proj_min = 0
            for t in tasks:
                sessions_t = await ts_repo.list_by_task(session, t.id)
                spent = sum(s.duration_min or 0 for s in sessions_t)
                proj_min += spent
            proj_hr = round(proj_min / 60, 1)
            deadline_str = proj.deadline.strftime("%d.%m.%Y") if proj.deadline else "—"
            lines.append(f"\n📂 {proj.name} · {proj_hr} ч · дедлайн {deadline_str}")
            for t in tasks:
                sessions_t = await ts_repo.list_by_task(session, t.id)
                spent = sum(s.duration_min or 0 for s in sessions_t)
                spent_hr = round(spent / 60, 1)
                quota_str = f"{t.hour_quota} ч" if t.hour_quota else "—"
                t_deadline = t.deadline.strftime("%d.%m.%Y") if t.deadline else "—"
                status_label = {"open": "🔵", "in_progress": "⚠️", "done": "✅", "needs_review": "🔍", "needs_testing": "🧪", "needs_clarification": "❓", "blocked": "🚫"}.get(t.status, t.status)
                lines.append(f"  · {status_label} {t.name} · {spent_hr} ч (квота {quota_str}) · {t_deadline}")
        await session.commit()
    text = "\n".join(lines) if lines else "Нет проектов."
    if len(text) > 4000:
        text = text[:3997] + "..."
    back_builder = InlineKeyboardBuilder()
    back_builder.row(InlineKeyboardButton(text="← К списку пользователей", callback_data="admin_tasks_stats"))
    back_builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    await callback.message.edit_text(
        text,
        reply_markup=back_builder.as_markup(),
    )
    await callback.answer()


# Импорт проектов/задач из MD
@router.callback_query(F.data == "admin_import_md")
async def admin_import_md_start(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    await state.set_state(AdminActions.import_md_wait_file)
    await callback.message.edit_text(
        "Импорт из MD: загрузите файл по образцу или вставьте текст в чат."
    )
    template_path = Path(__file__).resolve().parent.parent.parent / "docs" / "import_template.md"
    if template_path.exists():
        contents = template_path.read_text(encoding="utf-8")
        await callback.message.answer_document(
            BufferedInputFile(contents.encode("utf-8"), filename="import_template.md"),
            caption="Заполните по образцу и отправьте файл обратно. Можно отправить файл или вставить текст в чат.",
        )
    await callback.answer()


@router.message(AdminActions.import_md_wait_file, F.document)
async def admin_import_md_document(message: Message, state: FSMContext, session_factory):
    doc = message.document
    if not doc.file_name or not doc.file_name.lower().endswith(".md"):
        await message.answer("Отправьте файл с расширением .md")
        return
    try:
        import io
        file = await message.bot.get_file(doc.file_id)
        buf = io.BytesIO()
        await message.bot.download_file(file.file_path, buf)
        text = buf.getvalue().decode("utf-8", errors="replace")
    except Exception as e:
        await message.answer(f"Не удалось прочитать файл: {e}")
        return
    await _admin_import_md_parsed(message, state, session_factory, text)


@router.message(AdminActions.import_md_wait_file, F.text)
async def admin_import_md_text(message: Message, state: FSMContext, session_factory):
    await _admin_import_md_parsed(message, state, session_factory, message.text or "")


async def _admin_import_md_parsed(message: Message, state: FSMContext, session_factory, text: str):
    data, errors = parse_md_import(text)
    if errors:
        await message.answer(
            "Ошибки в файле:\n" + "\n".join(errors[:15]) + ("\n..." if len(errors) > 15 else ""),
        )
        return
    if not data:
        await message.answer("В файле не найдено ни одного проекта. Проверьте формат.")
        return
    # Сериализуем для state
    import_data = []
    for pname, pdate, pquota, tasks in data:
        import_data.append({
            "name": pname,
            "deadline": pdate.isoformat() if pdate else None,
            "quota": str(pquota) if pquota is not None else None,
            "tasks": [
                {
                    "name": tname,
                    "deadline": td.isoformat() if td else None,
                    "quota": str(tq) if tq is not None else None,
                }
                for tname, td, tq in tasks
            ],
        })
    total_projects = len(import_data)
    total_tasks = sum(len(p["tasks"]) for p in import_data)
    await state.update_data(import_data=import_data)
    await state.set_state(AdminActions.import_md_wait_user)
    if not session_factory:
        await message.answer("Ошибка конфигурации.")
        await state.clear()
        return
    async with session_factory() as session:
        users = await user_repo.list_active(session)
        await session.commit()
    if not users:
        await message.answer("Нет активных пользователей для импорта.")
        await state.clear()
        return
    await message.answer(
        f"Найдено проектов: {total_projects}, задач: {total_tasks}.\nВыберите пользователя:",
        reply_markup=admin_import_users_keyboard(users),
    )


@router.callback_query(AdminActions.import_md_wait_user, F.data.startswith("admin_import_user:"))
async def admin_import_md_user_selected(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    try:
        user_id = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        await callback.answer("Ошибка")
        return
    await state.update_data(import_user_id=user_id)
    await state.set_state(AdminActions.import_md_confirm)
    data = await state.get_data()
    import_data = data.get("import_data") or []
    total_p = len(import_data)
    total_t = sum(len(p["tasks"]) for p in import_data)
    await callback.message.edit_text(
        f"Создать {total_p} проектов и {total_t} задач пользователю (id={user_id})?",
        reply_markup=admin_import_confirm_keyboard(),
    )
    await callback.answer()


@router.callback_query(AdminActions.import_md_confirm, F.data == "admin_import_confirm_yes")
async def admin_import_md_confirm_yes(callback: CallbackQuery, state: FSMContext, user: User | None, session_factory):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    data = await state.get_data()
    import_data = data.get("import_data") or []
    user_id = data.get("import_user_id")
    if not session_factory or not import_data or user_id is None:
        await callback.answer("Ошибка данных")
        await state.clear()
        return
    from datetime import date as date_type
    from decimal import Decimal
    created_p, created_t = 0, 0
    async with session_factory() as session:
        for p in import_data:
            p_deadline = date_type.fromisoformat(p["deadline"]) if p.get("deadline") else None
            p_quota = Decimal(p["quota"]) if p.get("quota") else None
            project = await project_repo.create(
                session, user_id, p["name"], hour_quota=p_quota, deadline=p_deadline
            )
            created_p += 1
            for t in p.get("tasks") or []:
                t_deadline = date_type.fromisoformat(t["deadline"]) if t.get("deadline") else None
                t_quota = Decimal(t["quota"]) if t.get("quota") else None
                await task_repo.create(
                    session, project.id, t["name"], hour_quota=t_quota, deadline=t_deadline
                )
                created_t += 1
        await session.commit()
    await state.clear()
    is_sa = user.role == "superadmin" if user else False
    await callback.message.edit_text(
        f"Готово: создано проектов {created_p}, задач {created_t}.",
        reply_markup=admin_panel_inline(is_superadmin=is_sa),
    )
    await callback.answer()


@router.callback_query(F.data == "admin_import_confirm_no")
@router.callback_query(F.data == "admin_import_cancel")
async def admin_import_cancel(callback: CallbackQuery, state: FSMContext, user: User | None = None):
    if not _is_admin(user):
        await callback.answer("Нет доступа")
        return
    await state.clear()
    await callback.message.edit_text(
        "Импорт отменён.",
        reply_markup=admin_panel_inline(is_superadmin=user.role == "superadmin" if user else False),
    )
    await callback.answer()


@router.callback_query()
async def callback_fallback(callback: CallbackQuery):
    """Любой необработанный callback — снимаем «загрузку»."""
    await callback.answer()
