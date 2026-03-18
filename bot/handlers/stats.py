""" 📊 Моя статистика, 📝 Записи сегодня, 📥 Excel-отчёт, ручной ввод """
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from bot.filters import IsActive
from bot.keyboards.inline import (
    go_main_menu,
    manual_confirm_keyboard,
    manual_projects_keyboard,
    manual_tasks_keyboard,
    session_delete_confirm_keyboard,
    session_edit_confirm_keyboard,
    stats_buttons,
    today_records_keyboard,
)
from bot.states.states import ManualEntry, SessionEdit
from db.models import User
from db.repositories import project as project_repo
from db.repositories import task as task_repo
from db.repositories import time_session as ts_repo
from services.stats import (
    format_duration,
    format_money,
    month_stats,
    stats_by_projects,
    today_stats,
    week_stats,
)
from loguru import logger
from services.tracking import _ensure_utc as ensure_utc_dt, add_manual_entry
from services.excel import build_report

router = Router(name="stats")

DATE_FMT = "%d.%m.%Y"


def _parse_date(s: str) -> date | None:
    s = (s or "").strip().lower()
    today = date.today()
    if s == "вчера":
        return today - __import__("datetime").timedelta(days=1)
    if s == "позавчера":
        return today - __import__("datetime").timedelta(days=2)
    try:
        return datetime.strptime(s, "%d.%m.%Y").date()
    except ValueError:
        return None


async def _render_my_stats(session_factory, user: User):
    if not session_factory:
        return None, None
    async with session_factory() as session:
        t_min, t_count, t_sum = await today_stats(session, user.id, user.timezone)
        w_min, w_sum = await week_stats(session, user.id, user.timezone)
        now = datetime.now()
        m_min, m_sum, work_days, avg_day = await month_stats(
            session, user.id, now.year, now.month, user.timezone
        )
        by_proj = await stats_by_projects(
            session, user.id, now.year, now.month, user.timezone
        )
        await session.commit()
    rate_str = f"{user.rate_per_hour:,.0f} ₽/ч".replace(",", " ") if user.rate_per_hour else "—"
    today_str = format_duration(t_min)
    week_str = format_duration(w_min)
    month_str = format_duration(m_min)
    month_names = {1: "январь", 2: "февраль", 3: "март", 4: "апрель", 5: "май", 6: "июнь",
                   7: "июль", 8: "август", 9: "сентябрь", 10: "октябрь", 11: "ноябрь", 12: "декабрь"}
    month_name = month_names.get(now.month, str(now.month))
    text = (
        f"👤 {user.full_name} · {rate_str}\n"
        f"📅 Сегодня: {date.today().strftime(DATE_FMT)}\n\n"
        f"━━━ СЕГОДНЯ ━━━\n"
        f"⏱ Отработано: {today_str}\n"
        f"📝 Записей: {t_count}\n"
        f"💰 Сумма: {format_money(t_sum)}\n\n"
        f"━━━ НЕДЕЛЯ ━━━\n"
        f"⏱ Отработано: {week_str}\n"
        f"💰 Сумма: {format_money(w_sum)}\n\n"
        f"━━━ МЕСЯЦ ({month_name}) ━━━\n"
        f"⏱ Отработано: {month_str}\n"
        f"💰 Сумма: {format_money(m_sum)}\n"
        f"📆 Рабочих дней: {work_days}\n"
        f"⏱ Среднее/день: {format_duration(int(avg_day))}\n\n"
        f"━━━ ПО ПРОЕКТАМ ━━━\n"
    )
    for name, mins, amt in by_proj:
        text += f"📂 {name}: {format_duration(mins)}\n"
    return text, stats_buttons()


# 📊 Моя статистика
@router.message(IsActive(), F.text == "📊 Моя статистика")
async def my_stats(message: Message, user: User, session_factory):
    text, markup = await _render_my_stats(session_factory, user)
    if text is None:
        await message.answer("Ошибка конфигурации.")
        return
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data == "menu_stats")
async def cb_menu_stats(callback: CallbackQuery, user: User | None, session_factory=None):
    if not user or user.status != "active":
        await callback.answer("Используйте /start")
        return
    text, markup = await _render_my_stats(session_factory, user)
    if text is None:
        await callback.answer("Ошибка конфигурации.")
        return
    await callback.message.answer(text, reply_markup=markup)
    await callback.answer()


# 📝 Записи сегодня
@router.message(IsActive(), F.text == "📝 Записи сегодня")
@router.callback_query(F.data == "stats_today")
async def records_today(event: Message | CallbackQuery, user: User, session_factory):
    if isinstance(event, CallbackQuery):
        message = event.message
        await event.answer()
    else:
        message = event
    if not session_factory:
        await message.answer("Ошибка конфигурации.")
        if isinstance(event, CallbackQuery):
            await event.answer()
        return
    from datetime import timezone as tz
    from services.stats import day_start_end, user_tz_now
    today = user_tz_now(user.timezone).date()
    start, end = day_start_end(today, user.timezone)
    start_utc = start.astimezone(tz.utc)
    end_utc = end.astimezone(tz.utc)
    async with session_factory() as session:
        sessions = await ts_repo.list_by_user(session, user.id, start_utc, end_utc)
        await session.commit()
    today_sessions = list(sessions)
    if not today_sessions:
        await message.answer("За сегодня записей нет.", reply_markup=go_main_menu())
        if isinstance(event, CallbackQuery):
            await event.answer()
        return
    from db.repositories import task as task_repo
    from db.repositories import project as project_repo
    lines = []
    session_labels = []
    total_min = 0
    total_amount = Decimal(0)
    import zoneinfo
    try:
        user_tz = zoneinfo.ZoneInfo(user.timezone)
    except Exception:
        user_tz = __import__("datetime").timezone.utc
    for i, s in enumerate(today_sessions, 1):
        async with session_factory() as session:
            task = await task_repo.get_by_id(session, s.task_id)
            project = await project_repo.get_by_id(session, task.project_id) if task else None
            await session.commit()
        task_name = task.name if task else "—"
        proj_name = project.name if project else "—"
        start_utc = ensure_utc_dt(s.started_at) if s.started_at else None
        end_utc = ensure_utc_dt(s.ended_at) if s.ended_at else None
        start_dt = start_utc.astimezone(user_tz) if start_utc else None
        end_dt = end_utc.astimezone(user_tz) if end_utc else None
        start_t = start_dt.strftime("%H:%M") if start_dt else "—"
        end_t = end_dt.strftime("%H:%M") if end_dt else "—"
        dur = s.duration_min or 0
        amt = s.amount or 0
        total_min += dur
        total_amount += amt
        manual = " ✏️" if s.is_manual else ""
        lines.append(
            f"{i}. {task_name} · {proj_name}\n"
            f"   ⏱ {start_t} — {end_t} ({format_duration(dur)}) · {format_money(amt)}{manual}"
        )
        session_labels.append((s.id, f"{i}. {task_name} · {proj_name}"))
    text = (
        f"📅 {today.strftime(DATE_FMT)}\n\n"
        + "\n\n".join(lines)
        + f"\n\nИтого: {format_duration(total_min)} · {format_money(total_amount)}"
    )
    await message.answer(text, reply_markup=today_records_keyboard(session_labels))


@router.callback_query(IsActive(), F.data.startswith("session_delete:"))
async def session_delete_confirm(callback: CallbackQuery, user: User):
    session_id = callback.data.split(":")[1]
    await callback.message.edit_text(
        "Удалить эту запись?",
        reply_markup=session_delete_confirm_keyboard(UUID(session_id)),
    )
    await callback.answer()


@router.callback_query(IsActive(), F.data.startswith("session_delete_yes:"))
async def session_delete_yes(callback: CallbackQuery, user: User, session_factory):
    session_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        deleted = await ts_repo.delete(session, session_id, user.id)
        await session.commit()
    if not deleted:
        await callback.answer("Запись не найдена")
        return
    await callback.message.edit_text("Запись удалена.")
    await callback.message.answer("Выберите действие:", reply_markup=go_main_menu())
    await callback.answer()


# 📥 Excel-отчёт
@router.message(IsActive(), F.text == "📥 Excel-отчёт")
@router.callback_query(F.data == "stats_excel")
async def excel_report(event: Message | CallbackQuery, user: User, session_factory):
    if isinstance(event, CallbackQuery):
        message = event.message
        await event.answer()
    else:
        message = event
    if not session_factory:
        await message.answer("Ошибка конфигурации.")
        return
    try:
        now = datetime.now()
        async with session_factory() as session:
            total_min, total_amount, work_days, avg_day = await month_stats(
                session, user.id, now.year, now.month, user.timezone
            )
            by_proj = await stats_by_projects(
                session, user.id, now.year, now.month, user.timezone
            )
            sessions = await ts_repo.list_by_user(session, user.id)
            await session.commit()
        # Детализация за месяц
        import zoneinfo
        try:
            tz = zoneinfo.ZoneInfo(user.timezone)
        except Exception:
            tz = timezone.utc
        start = datetime(now.year, now.month, 1, tzinfo=tz)
        if now.month == 12:
            end = datetime(now.year + 1, 1, 1, tzinfo=tz)
        else:
            end = datetime(now.year, now.month + 1, 1, tzinfo=tz)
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
            projects = await project_repo.list_by_user(session, user.id, None)
            for proj in projects:
                tasks = await task_repo.list_by_project(session, proj.id)
                for t in tasks:
                    sessions_t = await ts_repo.list_by_task(session, t.id)
                    spent_min = sum(s.duration_min or 0 for s in sessions_t)
                    spent_hr = round(spent_min / 60, 2)
                    quota_hr = float(t.hour_quota) if t.hour_quota else None
                    deadline_str = t.deadline.strftime(DATE_FMT) if t.deadline else "—"
                    completed_str = (
                        t.completed_at.strftime(DATE_FMT) if t.completed_at else "—"
                    )
                    if t.completed_at and t.deadline:
                        from datetime import date as date_type
                        comp_d = t.completed_at.date() if hasattr(t.completed_at, "date") else t.completed_at
                        if comp_d < t.deadline:
                            assessment = "раньше срока"
                        elif comp_d > t.deadline:
                            assessment = "задержка"
                        else:
                            assessment = "в срок"
                    else:
                        assessment = "—"
                    tasks_summary.append((
                        proj.name,
                        t.name,
                        t.status,
                        quota_hr if quota_hr is not None else "",
                        spent_hr,
                        deadline_str,
                        completed_str,
                        assessment,
                    ))
            await session.commit()
        buf = build_report(
            user_name=user.full_name,
            rate_per_hour=user.rate_per_hour or Decimal(0),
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
        username = (user.username or str(user.id))[:50]
        filename = f"report_{username}_{now.year}_{now.month:02d}.xlsx"
        doc = BufferedInputFile(buf.read(), filename=filename)
        await message.answer_document(document=doc)
    except Exception as e:
        logger.exception("Excel report failed for user_id={}", user.id)
        await message.answer(
            "Не удалось сформировать Excel-отчёт. Попробуйте позже или обратитесь к администратору.",
            reply_markup=go_main_menu(),
        )


# Ручной ввод — упрощённо: через «⏰ Добавить запись вручную»
@router.message(IsActive(), F.text == "⏰ Добавить запись вручную")
@router.callback_query(F.data == "stats_manual")
async def manual_entry_start(event: Message | CallbackQuery, state: FSMContext, user: User, session_factory):
    if isinstance(event, CallbackQuery):
        message = event.message
        try:
            await event.answer()
        except Exception:
            pass
    else:
        message = event
    try:
        if not session_factory:
            await message.answer("Ошибка конфигурации.")
            return
        async with session_factory() as session:
            projects = await project_repo.list_by_user(session, user.id, None)
            await session.commit()
        if not projects:
            await message.answer("Сначала создайте проект в 📁 Мои проекты.", reply_markup=go_main_menu())
            return
        await state.set_state(ManualEntry.select_project)
        await message.answer(
            "Выберите проект для добавления записи:",
            reply_markup=manual_projects_keyboard(projects),
        )
    except Exception:
        await message.answer("Не удалось открыть список проектов. Попробуйте позже.", reply_markup=go_main_menu())


def _parse_time_range(s: str) -> tuple[str, int | None, int | None]:
    """Парсит '09:30 - 13:45'. Возвращает ('ok', m1, m2) или ('format', None, None) или ('end_before', m1, m2)."""
    s = (s or "").strip()
    if "-" not in s:
        return ("format", None, None)
    a, b = s.split("-", 1)
    a, b = a.strip(), b.strip()
    try:
        t1 = datetime.strptime(a, "%H:%M")
        t2 = datetime.strptime(b, "%H:%M")
        m1 = t1.hour * 60 + t1.minute
        m2 = t2.hour * 60 + t2.minute
        if m2 <= m1:
            return ("end_before", m1, m2)
        return ("ok", m1, m2)
    except ValueError:
        return ("format", None, None)


@router.callback_query(ManualEntry.select_project, F.data.startswith("manual_proj:"))
async def manual_select_project(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    project_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Проект не найден")
            return
        tasks = await task_repo.list_by_project(session, project_id)
        await session.commit()
    if not tasks:
        await callback.answer("В проекте нет задач. Добавьте задачу в 📁 Мои проекты.")
        return
    await state.update_data(manual_project_id=str(project_id))
    await state.set_state(ManualEntry.select_task)
    await callback.message.edit_text(
        "Выберите задачу:",
        reply_markup=manual_tasks_keyboard(tasks, project_id),
    )
    await callback.answer()


@router.callback_query(ManualEntry.select_task, F.data.startswith("manual_task:"))
async def manual_select_task(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    task_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Задача не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        await session.commit()
    await state.update_data(
        manual_task_id=str(task_id),
        manual_project_name=project.name,
        manual_task_name=task.name,
    )
    await state.set_state(ManualEntry.input_date)
    await callback.message.edit_text(
        "Введите дату работы (ДД.ММ.ГГГГ или вчера, позавчера). До сегодня включительно:"
    )
    await callback.answer()


@router.callback_query(ManualEntry.select_project, F.data == "manual_cancel")
@router.callback_query(ManualEntry.select_task, F.data == "manual_back_projects")
async def manual_cancel_or_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("Добавление записи отменено.", reply_markup=go_main_menu())
    await callback.answer()


@router.message(ManualEntry.input_date, F.text)
async def manual_input_date(message: Message, state: FSMContext, user: User):
    d = _parse_date(message.text or "")
    if not d:
        await message.answer(
            "Неверный формат даты. Нужно ДД.ММ.ГГГГ (например 15.03.2026) или слова вчера/позавчера."
        )
        return
    today = date.today()
    if d > today:
        await message.answer("Дата не может быть в будущем. Напиши правильную дату.")
        return
    year_start = date(today.year, 1, 1)
    if d < year_start:
        await message.answer(
            f"Укажите дату в пределах {today.year} года: с 01.01.{today.year} по {today.strftime(DATE_FMT)}."
        )
        return
    await state.update_data(manual_date=d.isoformat())
    await state.set_state(ManualEntry.input_time)
    await message.answer("Введите временной диапазон (формат 09:30 - 13:45):")


@router.message(ManualEntry.input_time, F.text)
async def manual_input_time(message: Message, state: FSMContext, user: User):
    kind, m1, m2 = _parse_time_range(message.text or "")
    if kind == "format":
        await message.answer(
            "Неверный формат времени. Нужно два времени через дефис, например 09:30 - 13:45."
        )
        return
    if kind == "end_before":
        await message.answer("Время окончания должно быть позже времени начала.")
        return
    assert kind == "ok" and m1 is not None and m2 is not None
    dur_min = m2 - m1
    if dur_min <= 0:
        await message.answer(
            "Длительность не может быть нулевой или отрицательной. Укажите корректный диапазон."
        )
        return
    await state.update_data(manual_time_start_min=m1, manual_time_end_min=m2)
    await state.set_state(ManualEntry.confirm)
    data = await state.get_data()
    d = date.fromisoformat(data["manual_date"])
    start_str = f"{m1 // 60:02d}:{m1 % 60:02d}"
    end_str = f"{m2 // 60:02d}:{m2 % 60:02d}"
    dur_min = m2 - m1
    await message.answer(
        f"Проверьте:\n"
        f"Дата: {d.strftime(DATE_FMT)}\n"
        f"Время: {start_str} — {end_str} ({format_duration(dur_min)})\n"
        f"Проект: {data.get('manual_project_name', '—')}\n"
        f"Задача: {data.get('manual_task_name', '—')}",
        reply_markup=manual_confirm_keyboard(),
    )


@router.callback_query(ManualEntry.confirm, F.data == "manual_confirm_yes")
async def manual_confirm_save(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    data = await state.get_data()
    task_id = UUID(data["manual_task_id"])
    d = date.fromisoformat(data["manual_date"])
    m1 = int(data["manual_time_start_min"])
    m2 = int(data["manual_time_end_min"])
    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(user.timezone)
    except Exception:
        tz = timezone.utc
    started_at = datetime(d.year, d.month, d.day, m1 // 60, m1 % 60, tzinfo=tz)
    ended_at = datetime(d.year, d.month, d.day, m2 // 60, m2 % 60, tzinfo=tz)
    if not session_factory:
        await callback.answer("Ошибка")
        await state.clear()
        return
    overlap_warn = ""
    async with session_factory() as session:
        day_start = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=started_at.tzinfo)
        day_end = datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=started_at.tzinfo)
        existing = await ts_repo.list_by_user(session, user.id, day_start, day_end)
        for s in existing:
            if not s.started_at or not s.ended_at:
                continue
            start_utc = ensure_utc_dt(started_at)
            end_utc = ensure_utc_dt(ended_at)
            s_start = ensure_utc_dt(s.started_at)
            s_end = ensure_utc_dt(s.ended_at)
            if start_utc < s_end and end_utc > s_start:
                overlap_warn = "\n⚠️ Внимание: период пересекается с другой записью за этот день."
                break
    try:
        async with session_factory() as session:
            await add_manual_entry(
                session,
                user.id,
                task_id,
                started_at,
                ended_at,
            )
            await session.commit()
    except ValueError as e:
        if "User or rate not found" in str(e):
            await callback.message.edit_text(
                "Не удалось сохранить запись. Укажите ставку в Настройках или попросите администратора установить ставку.",
                reply_markup=go_main_menu(),
            )
        else:
            await callback.message.edit_text(f"Ошибка сохранения: {e}", reply_markup=go_main_menu())
        await state.clear()
        await callback.answer()
        return
    except Exception as e:
        await callback.message.edit_text(
            "Не удалось сохранить запись. Укажите ставку в Настройках или попросите администратора установить ставку.",
            reply_markup=go_main_menu(),
        )
        await state.clear()
        await callback.answer()
        return
    await state.clear()
    dur_min = m2 - m1
    amount = (Decimal(dur_min) / 60) * (user.rate_per_hour or 0)
    await callback.message.edit_text(
        f"✅ Запись добавлена!\n"
        f"Дата: {d.strftime(DATE_FMT)}\n"
        f"Время: {format_duration(dur_min)}\n"
        f"Сумма: {format_money(amount)}\n"
        f"Тип: ✏️ Ручной ввод{overlap_warn}"
    )
    await callback.message.answer("Выберите действие:", reply_markup=go_main_menu())
    await callback.answer()


@router.callback_query(ManualEntry.confirm, F.data == "manual_confirm_no")
async def manual_confirm_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("Запись не сохранена.", reply_markup=go_main_menu())
    await callback.answer()


@router.callback_query(F.data.startswith("session_edit:"))
async def session_edit_start(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    """Редактирование записи времени. Без фильтра IsActive(), чтобы срабатывало из любого контекста."""
    try:
        session_id = UUID(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Ошибка формата.")
        try:
            await callback.message.answer("Ошибка формата.", reply_markup=go_main_menu())
        except Exception:
            pass
        return
    if not session_factory:
        await callback.answer("Ошибка конфигурации.")
        return
    try:
        await callback.answer()
    except Exception:
        pass
    try:
        async with session_factory() as session:
            ts = await ts_repo.get_by_id(session, session_id)
            await session.commit()
        if not ts or ts.user_id != user.id:
            await callback.message.answer("Запись не найдена.", reply_markup=go_main_menu())
            return
        if ts.ended_at is None:
            await callback.message.answer("Можно редактировать только завершённые записи.", reply_markup=go_main_menu())
            return
        await state.update_data(
            edit_session_id=str(session_id),
            edit_task_id=str(ts.task_id),
        )
        await state.set_state(SessionEdit.input_date)
        await callback.message.answer(
            "Введите новую дату записи (ДД.ММ.ГГГГ или вчера, позавчера). До сегодня включительно:"
        )
    except Exception:
        logger.exception("session_edit_start failed")
        try:
            await callback.message.answer("Произошла ошибка при входе в редактирование.", reply_markup=go_main_menu())
        except Exception:
            pass


@router.message(SessionEdit.input_date, F.text)
async def session_edit_date(message: Message, state: FSMContext, user: User):
    d = _parse_date(message.text or "")
    if not d:
        await message.answer(
            "Неверный формат даты. Нужно ДД.ММ.ГГГГ (например 15.03.2026) или слова вчера/позавчера."
        )
        return
    today = date.today()
    if d > today:
        await message.answer("Дата не может быть в будущем. Напиши правильную дату.")
        return
    year_start = date(today.year, 1, 1)
    if d < year_start:
        await message.answer(
            f"Укажите дату в пределах {today.year} года: с 01.01.{today.year} по {today.strftime(DATE_FMT)}."
        )
        return
    await state.update_data(edit_date=d.isoformat())
    await state.set_state(SessionEdit.input_time)
    await message.answer("Введите временной диапазон (формат 09:30 - 13:45):")


@router.message(SessionEdit.input_time, F.text)
async def session_edit_time(message: Message, state: FSMContext, user: User):
    kind, m1, m2 = _parse_time_range(message.text or "")
    if kind == "format":
        await message.answer(
            "Неверный формат времени. Нужно два времени через дефис, например 09:30 - 13:45."
        )
        return
    if kind == "end_before":
        await message.answer("Время окончания должно быть позже времени начала.")
        return
    assert kind == "ok" and m1 is not None and m2 is not None
    dur_min = m2 - m1
    if dur_min <= 0:
        await message.answer(
            "Длительность не может быть нулевой или отрицательной. Укажите корректный диапазон."
        )
        return
    await state.update_data(edit_time_start_min=m1, edit_time_end_min=m2)
    await state.set_state(SessionEdit.confirm)
    data = await state.get_data()
    d = date.fromisoformat(data["edit_date"])
    start_str = f"{m1 // 60:02d}:{m1 % 60:02d}"
    end_str = f"{m2 // 60:02d}:{m2 % 60:02d}"
    await message.answer(
        f"Проверьте изменения:\n"
        f"Дата: {d.strftime(DATE_FMT)}\n"
        f"Время: {start_str} — {end_str} ({format_duration(dur_min)})",
        reply_markup=session_edit_confirm_keyboard(UUID(data["edit_session_id"])),
    )


@router.callback_query(SessionEdit.confirm, F.data.startswith("session_edit_yes:"))
async def session_edit_confirm_save(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    session_id = UUID(callback.data.split(":")[1])
    data = await state.get_data()
    if data.get("edit_session_id") != str(session_id):
        await callback.answer("Ошибка")
        return
    d = date.fromisoformat(data["edit_date"])
    m1 = data["edit_time_start_min"]
    m2 = data["edit_time_end_min"]
    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(user.timezone)
    except Exception:
        tz = timezone.utc
    started_at = datetime(d.year, d.month, d.day, m1 // 60, m1 % 60, tzinfo=tz)
    ended_at = datetime(d.year, d.month, d.day, m2 // 60, m2 % 60, tzinfo=tz)
    dur_min = m2 - m1
    amount = (Decimal(dur_min) / 60) * (user.rate_per_hour or 0)
    if not session_factory:
        await callback.answer("Ошибка")
        await state.clear()
        return
    async with session_factory() as session:
        updated = await ts_repo.update(
            session, session_id, user.id,
            started_at=started_at,
            ended_at=ended_at,
            duration_min=dur_min,
            amount=amount,
        )
        await session.commit()
    await state.clear()
    if not updated:
        await callback.message.edit_text("Запись не найдена.", reply_markup=go_main_menu())
        await callback.answer()
        return
    await callback.message.edit_text(
        f"✅ Запись обновлена.\n"
        f"Дата: {d.strftime(DATE_FMT)}\n"
        f"Время: {format_duration(dur_min)}\n"
        f"Сумма: {format_money(amount)}"
    )
    await callback.message.answer("Выберите действие:", reply_markup=go_main_menu())
    await callback.answer()


@router.callback_query(IsActive(), F.data.startswith("task_manual_entry:"))
async def task_manual_entry_from_task(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    """Ручной ввод записи с предвыбранной задачей (из настроек задачи)."""
    task_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Задача не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        await session.commit()
    await state.update_data(
        manual_task_id=str(task_id),
        manual_project_id=str(project.id),
        manual_project_name=project.name,
        manual_task_name=task.name,
    )
    await state.set_state(ManualEntry.input_date)
    await callback.message.answer(
        f"Проект: {project.name}, Задача: {task.name}\n"
        "Введите дату работы (ДД.ММ.ГГГГ или вчера, позавчера). До сегодня включительно:"
    )
    await callback.answer()
