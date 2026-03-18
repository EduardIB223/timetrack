""" Трекинг: Начать работу, выбор проекта/задачи, лд (остановка) """
from datetime import datetime, timezone
from uuid import UUID

from aiogram import Router, F
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from loguru import logger

from aiogram.filters import BaseFilter
from bot.filters import IsActive, LdCommand, _normalize_ld
from bot.handlers.start import get_main_menu_content
from bot.keyboards.inline import (
    confirm_done_buttons,
    confirm_start_keyboard,
    done_after_keyboard,
    go_main_menu,
    no_projects_keyboard,
    projects_for_tracking,
    stop_timer_keyboard,
    task_settings_buttons,
    tasks_for_tracking,
    TASK_STATUS_LABELS,
)
from bot.states.states import ProjectCreate, TaskCreate, Tracking
from db.models import User
from db.repositories import project as project_repo
from db.repositories import task as task_repo
from db.repositories import time_session as ts_repo
from db.repositories import user as user_repo
from services.tracking import (
    AlreadyTrackingError,
    get_active_session,
    start_session,
    stop_session,
)
from services.stats import format_duration, format_money

router = Router(name="tracking")


async def _do_start_work(target, user: User, state: FSMContext, session_factory, is_callback: bool):
    if not session_factory:
        if is_callback:
            await target.answer("Ошибка конфигурации.")
        else:
            await target.answer("Ошибка конфигурации.")
        return
    async with session_factory() as session:
        active = await get_active_session(session, user.id)
        await session.commit()
    if active:
        msg = target.message if is_callback else target
        try:
            await msg.answer("У вас уже запущен таймер. Напишите лд чтобы остановить.")
        except TelegramNetworkError as e:
            logger.warning("Не удалось отправить ответ (сеть): {}", e)
        if is_callback:
            try:
                await target.answer()
            except Exception:
                pass
        return
    from datetime import date
    async with session_factory() as session:
        projects = await project_repo.list_by_user(session, user.id, None)
        await session.commit()
    if not projects:
        msg = target.message if is_callback else target
        await msg.answer(
            "У вас пока нет проектов. Создайте проект или откройте главное меню.",
            reply_markup=no_projects_keyboard(),
        )
        if is_callback:
            await target.answer()
        return
    month = date.today().strftime("%Y-%m")
    await state.set_state(Tracking.select_project)
    await state.update_data(track_month=month)
    msg = target.message if is_callback else target
    await msg.answer(
        "Выберите проект:",
        reply_markup=projects_for_tracking(projects, month),
    )
    if is_callback:
        await target.answer()


# Команда «лд» / «ld» — остановить таймер.
def _is_ld_stop(text: str | None) -> bool:
    if not text:
        return False
    for z in ("\ufeff", "\u200b", "\u200c", "\u200d", "\ufe0f", "\u00a0"):
        text = text.replace(z, "")
    t = text.strip().lower()
    if t in ("лд", "ld", "lda"):
        return True
    if len(t) == 2 and t[0] in "lл" and t[1] in "dд":
        return True
    return False


class LdStopFilter(BaseFilter):
    """Фильтр по сообщению: текст или caption — команда остановки таймера."""

    async def __call__(self, event: Message) -> bool:
        text = getattr(event, "text", None) or getattr(event, "caption", None)
        result = _is_ld_stop(text)
        if text is not None and len(str(text)) <= 10 and not result:
            logger.info("LdStopFilter: короткое сообщение не распознано как лд: {!r}", text)
        return result


# Только по тексту «лд» (без IsActive), проверка пользователя внутри — чтобы апдейт не уходил в «not handled»
@router.message(LdStopFilter())
async def cmd_ld_any(message: Message, user: User | None, state: FSMContext, session_factory=None):
    if not user or user.status != "active":
        await message.answer("Используйте /start для входа.")
        return
    await _stop_timer_and_confirm(user, state, session_factory, message, is_callback=False)


@router.message(IsActive(), LdStopFilter())
async def cmd_ld_direct(message: Message, user: User, state: FSMContext, session_factory):
    await _stop_timer_and_confirm(user, state, session_factory, message, is_callback=False)


@router.message(IsActive(), LdCommand())
async def cmd_ld(message: Message, user: User, state: FSMContext, session_factory):
    await _stop_timer_and_confirm(user, state, session_factory, message, is_callback=False)


# Запасной по состоянию (таймер запущен)
@router.message(IsActive(), Tracking.active, F.text.func(lambda t: _normalize_ld(t or "") in ("лд", "лда")))
async def cmd_ld_fallback(message: Message, user: User, state: FSMContext, session_factory):
    await _stop_timer_and_confirm(user, state, session_factory, message, is_callback=False)


# Кнопка «▶️ Начать работу» (reply или инлайн)
@router.message(IsActive(), F.text == "▶️ Начать работу")
async def start_work(message: Message, user: User, state: FSMContext, session_factory):
    await _do_start_work(message, user, state, session_factory, is_callback=False)


@router.callback_query(F.data == "menu_start")
async def cb_menu_start(callback: CallbackQuery, user: User | None, state: FSMContext, session_factory=None):
    if not user or user.status != "active":
        await callback.answer("Используйте /start")
        return
    await _do_start_work(callback, user, state, session_factory, is_callback=True)


@router.callback_query(Tracking.select_project, F.data.startswith("track_proj:"))
async def track_select_project(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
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
    await state.update_data(track_project_id=str(project_id))
    await state.set_state(Tracking.select_task)
    await callback.message.edit_text(
        "Выберите задачу:",
        reply_markup=tasks_for_tracking(tasks, project_id),
    )
    await callback.answer()


@router.callback_query(F.data == "track_new_project")
async def track_new_project_redirect(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(ProjectCreate.name)
    await callback.message.answer("Введите название проекта:")
    await callback.answer()


@router.callback_query(Tracking.select_task, F.data.startswith("track_add_task:"))
async def track_add_task_redirect(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    project_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Проект не найден")
            return
        await session.commit()
    await state.clear()
    await state.update_data(task_project_id=str(project_id))
    await state.set_state(TaskCreate.name)
    await callback.message.edit_text("Введите название задачи:")
    await callback.answer()


@router.callback_query(Tracking.select_task, F.data == "track_back_to_projects")
async def track_back_to_projects(
    callback: CallbackQuery, state: FSMContext, user: User, session_factory
):
    """Назад из выбора задачи — к списку проектов."""
    await state.set_state(Tracking.select_project)
    await state.update_data(track_project_id=None)
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        projects = await project_repo.list_by_user(session, user.id, None)
    await callback.message.edit_text(
        "Выберите проект:",
        reply_markup=projects_for_tracking(projects),
    )
    await callback.answer()


@router.callback_query(F.data == "track_back_projects")
async def track_back_projects(
    callback: CallbackQuery, state: FSMContext, user: User, session_factory
):
    """Назад из выбора проекта — полное главное меню."""
    await state.clear()
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.answer()
    text, markup = await get_main_menu_content(user, session_factory)
    await callback.message.answer(text, reply_markup=markup)


@router.callback_query(Tracking.select_task, F.data.startswith("track_task:"))
async def track_select_task(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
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
        track_task_id=str(task_id),
        track_project_id=str(project.id),
        track_project_name=project.name,
        track_task_name=task.name,
    )
    await state.set_state(Tracking.confirm_start)
    await callback.message.edit_text(
        f"Проект: {project.name}\nЗадача: {task.name}\n\nХотите приступить к работе?",
        reply_markup=confirm_start_keyboard(task_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("track_confirm_start:"))
async def track_confirm_start(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    task_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    data = await state.get_data()
    # Если пришли с экрана задачи (не из выбора «Приступить» после выбора задачи) — показать подтверждение
    current_state = await state.get_state()
    if current_state != "Tracking:confirm_start":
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
            track_task_id=str(task_id),
            track_project_id=str(project.id),
            track_project_name=project.name,
            track_task_name=task.name,
        )
        await state.set_state(Tracking.confirm_start)
        await callback.message.edit_text(
            f"Проект: {project.name}\nЗадача: {task.name}\n\nХотите приступить к работе?",
            reply_markup=confirm_start_keyboard(task_id),
        )
        await callback.answer()
        return
    project_name = data.get("track_project_name", "—")
    task_name = data.get("track_task_name", "—")
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Задача не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        try:
            await start_session(session, user.id, task_id)
            await session.commit()
        except AlreadyTrackingError:
            await callback.answer("Уже идёт трекинг")
            return
        except ValueError as e:
            if "User or rate not found" in str(e):
                await callback.answer(
                    "Не указана ставка. Попросите администратора установить её или укажите в Настройках.",
                    show_alert=True,
                )
                return
            raise
    await state.update_data(
        track_task_id=str(task_id),
        track_project_name=project_name,
        track_task_name=task_name,
    )
    await state.set_state(Tracking.active)
    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(user.timezone)
    except Exception:
        tz = timezone.utc
    started = datetime.now(timezone.utc)
    started_local = started.astimezone(tz)
    time_str = started_local.strftime("%H:%M")
    await callback.message.edit_text(
        f"⏱️ Таймер запущен!\n\n"
        f"Проект: {project.name}\n"
        f"Задача: {task.name}\n"
        f"Начало: {time_str}\n\n"
        "Напишите лд когда закончите.",
        reply_markup=stop_timer_keyboard(),
    )
    await callback.answer()


@router.callback_query(Tracking.confirm_start, F.data.startswith("track_edit_task:"))
async def track_edit_task(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    task_id = UUID(callback.data.split(":")[1])
    await state.clear()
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
        sessions = await ts_repo.list_by_task(session, task_id)
        total_min = sum(s.duration_min or 0 for s in sessions)
        await session.commit()
    from services.stats import format_duration
    total_hr = round(total_min / 60, 2) if total_min else 0
    status_label = TASK_STATUS_LABELS.get(task.status, task.status)
    await callback.message.edit_text(
        f"Задача: {task.name}\nСтатус: {status_label}\nПотрачено: {total_hr} ч\n\n"
        "Используйте кнопки ниже.",
        reply_markup=task_settings_buttons(task_id, task_status=task.status, project_id=project.id),
    )
    await callback.answer()


async def _notify_admins_task_status(bot, session_factory, user: User, task_name: str, project_name: str, status_label: str, duration_min: int):
    """Отправить всем админам уведомление о статусе задачи."""
    if not session_factory:
        return
    from services.stats import format_duration
    user_label = user.full_name or f"@{user.username}" or str(user.id)
    text = f"📢 {user_label} · задача «{task_name}» (проект «{project_name}»): {status_label}. Потрачено: {format_duration(duration_min)}."
    try:
        async with session_factory() as session:
            from db.repositories import user as user_repo
            admins = await user_repo.list_admins(session)
            await session.commit()
        for admin in admins:
            if admin.id == user.id:
                continue
            try:
                await bot.send_message(admin.id, text)
            except (TelegramNetworkError, Exception):
                pass
    except Exception:
        pass


async def _stop_timer_and_confirm(user: User, state: FSMContext, session_factory, reply_target, *, is_callback: bool):
    """Общая логика остановки таймера и показа «Сессия завершена» (для cmd_ld и track_stop_timer)."""
    if not session_factory:
        if is_callback:
            await reply_target.answer("Ошибка конфигурации.")
        else:
            await reply_target.answer("Ошибка конфигурации.")
        return
    async with session_factory() as session:
        active = await get_active_session(session, user.id)
        if not active:
            msg = reply_target.message if is_callback else reply_target
            await msg.answer("Нет активной сессии. Запустите таймер через ▶️ Начать работу.")
            if is_callback:
                await reply_target.answer()
            return
        await stop_session(session, user.id)
        await session.commit()
        finished = await ts_repo.get_by_id(session, active.id)
        await session.commit()
    await state.set_state(Tracking.confirm_done)
    await state.update_data(confirm_session_id=str(finished.id), confirm_task_id=str(finished.task_id))
    msg = reply_target.message if is_callback else reply_target
    await msg.answer(
        "Таймер остановлен.\n\nКак завершаем задачу?",
        reply_markup=confirm_done_buttons(finished.id),
    )
    if is_callback:
        await reply_target.answer()


@router.callback_query(F.data == "track_stop_timer")
async def cb_stop_timer(callback: CallbackQuery, user: User | None, state: FSMContext, session_factory=None):
    if not user or user.status != "active":
        await callback.answer("Используйте /start")
        return
    await _stop_timer_and_confirm(user, state, session_factory, callback, is_callback=True)


@router.callback_query(Tracking.confirm_done, F.data.startswith("done_yes:"))
async def done_yes(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    session_id = UUID(callback.data.split(":")[1])
    data = await state.get_data()
    task_id_str = data.get("confirm_task_id")
    if not session_factory or not task_id_str:
        await callback.answer("Ошибка")
        return
    from db.models import TaskStatus
    from datetime import datetime, timezone
    task_id = UUID(task_id_str)
    completed_at = datetime.now(timezone.utc)
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        task_deadline = task.deadline if task else None
        project_id = task.project_id if task else None
        await task_repo.set_status(
            session,
            task_id,
            TaskStatus.done,
            completed_at=completed_at,
        )
        await session.commit()
    if task and user.notif_enabled("early") and task_deadline and completed_at.date() < task_deadline:
        days_early = (task_deadline - completed_at.date()).days
        try:
            await callback.bot.send_message(
                user.id,
                f"🚀 Отлично! Вы завершили задачу «{task.name}» на {days_early} дн. раньше дедлайна!",
            )
        except Exception:
            pass
    project_name = "—"
    duration_min = 0
    async with session_factory() as session:
        from db.repositories import project as project_repo
        if project_id:
            project = await project_repo.get_by_id(session, project_id)
            if project:
                project_name = project.name
                if project.deadline and user.notif_enabled("early"):
                    tasks = await task_repo.list_by_project(session, project_id)
                    all_done = all(t.status == "done" for t in tasks)
                    if all_done:
                        try:
                            await callback.bot.send_message(
                                user.id,
                                f"🎊 Поздравляем! Проект «{project.name}» завершён досрочно!",
                            )
                        except Exception:
                            pass
        ts = await ts_repo.get_by_id(session, session_id)
        if ts:
            duration_min = ts.duration_min or 0
        await session.commit()
    # Уведомление админам только по кнопке «Уведомить администратора о статусе задачи», не автоматически
    await state.update_data(confirm_done_status="done")
    await callback.message.edit_text(
        "Задача помечена выполненной. Продолжить работу?",
        reply_markup=done_after_keyboard(show_project_done=True),
    )
    await callback.answer()


_STATUS_CODE_MAP = {
    "r": ("needs_review", "требуется проверка"),
    "t": ("needs_testing", "требуется тестирование"),
    "c": ("needs_clarification", "требуется уточнение"),
    "b": ("blocked", "есть блокер"),
}


@router.callback_query(Tracking.confirm_done, F.data.startswith("done_status:"))
async def done_status(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    """Установка статуса задачи: на проверку, на тестирование, уточнение, блокер."""
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("Ошибка")
        return
    _, session_id_str, code = parts[0], parts[1], parts[2]
    if code not in _STATUS_CODE_MAP:
        await callback.answer("Ошибка")
        return
    status_value, status_label = _STATUS_CODE_MAP[code]
    data = await state.get_data()
    task_id_str = data.get("confirm_task_id")
    if not session_factory or not task_id_str:
        await callback.answer("Ошибка")
        return
    from db.models import TaskStatus
    from datetime import datetime, timezone
    session_id = UUID(session_id_str)
    task_id = UUID(task_id_str)
    completed_at = datetime.now(timezone.utc)
    task = None
    project_name = "—"
    duration_min = 0
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Задача не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id) if task else None
        if project:
            project_name = project.name
        status_enum = getattr(TaskStatus, status_value, None) or TaskStatus.done
        await task_repo.set_status(session, task_id, status_enum, completed_at=completed_at)
        ts = await ts_repo.get_by_id(session, session_id)
        if ts:
            duration_min = ts.duration_min or 0
        await session.commit()
    # Уведомление админам только по кнопке, не при смене статуса
    await state.update_data(confirm_done_status=status_value)
    await callback.message.edit_text(
        f"Статус задачи: {status_label}. Продолжить работу?",
        reply_markup=done_after_keyboard(show_project_done=False),
    )
    await callback.answer()


@router.callback_query(Tracking.confirm_done, F.data.startswith("done_no:"))
async def done_no(callback: CallbackQuery, state: FSMContext, user: User):
    await state.update_data(confirm_done_status=None)
    await callback.message.edit_text(
        "Время засчитано. Задача не выполнена.",
        reply_markup=done_after_keyboard(show_project_done=False),
    )
    await callback.answer()


@router.callback_query(Tracking.confirm_done, F.data == "done_notify_task")
async def done_notify_task(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    """Уведомить админов о том, что пользователь отметил задачу (с учётом реального статуса)."""
    data = await state.get_data()
    task_name = data.get("track_task_name") or "—"
    project_name = data.get("track_project_name") or "—"
    status = data.get("confirm_done_status")
    status_labels = {
        "done": "выполненной",
        "needs_review": "как «требуется проверка»",
        "needs_testing": "как «требуется тестирование»",
        "needs_clarification": "как «требуется уточнение»",
        "blocked": "как «есть блокер»",
    }
    status_phrase = status_labels.get(status, "выполненной" if status else "выполненной")
    user_label = user.full_name or f"@{user.username}" or str(user.id)
    text = f"📢 Пользователь {user_label} отметил задачу «{task_name}» {status_phrase} (проект «{project_name}»)."
    if not session_factory:
        await callback.answer("Ошибка")
        return
    try:
        async with session_factory() as session:
            admins = await user_repo.list_admins(session)
            await session.commit()
        for admin in admins:
            if admin.id == user.id:
                continue
            try:
                await callback.bot.send_message(admin.id, text)
            except (TelegramNetworkError, Exception):
                pass
        await callback.answer("Администраторы уведомлены.")
    except Exception:
        await callback.answer("Не удалось отправить уведомление.")


@router.callback_query(Tracking.confirm_done, F.data == "done_notify_project")
async def done_notify_project(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    """Уведомить админов о том, что пользователь сообщает о завершении проекта."""
    data = await state.get_data()
    project_name = data.get("track_project_name") or "—"
    user_label = user.full_name or f"@{user.username}" or str(user.id)
    text = f"📢 Пользователь {user_label} сообщает: проект «{project_name}» завершён."
    if not session_factory:
        await callback.answer("Ошибка")
        return
    try:
        async with session_factory() as session:
            admins = await user_repo.list_admins(session)
            await session.commit()
        for admin in admins:
            if admin.id == user.id:
                continue
            try:
                await callback.bot.send_message(admin.id, text)
            except (TelegramNetworkError, Exception):
                pass
        await callback.answer("Администраторы уведомлены.")
    except Exception:
        await callback.answer("Не удалось отправить уведомление.")


@router.callback_query(Tracking.confirm_done, F.data == "done_menu")
async def done_go_menu(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    await state.clear()
    try:
        await callback.message.delete()
    except Exception:
        pass
    text, markup = await get_main_menu_content(user, session_factory)
    await callback.message.answer(text, reply_markup=markup)
    await callback.answer()


@router.callback_query(Tracking.confirm_done, F.data == "done_back_project")
async def done_back_to_project(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    data = await state.get_data()
    project_id_str = data.get("track_project_id")
    if not session_factory:
        await callback.answer("Ошибка")
        return
    if not project_id_str:
        await state.set_state(Tracking.select_project)
        month = data.get("track_month", "")
        async with session_factory() as session:
            projects = await project_repo.list_by_user(session, user.id, month or None)
            await session.commit()
        await callback.message.edit_text(
            "Выберите проект:",
            reply_markup=projects_for_tracking(projects, month or None),
        )
        await callback.answer()
        return
    project_id = UUID(project_id_str)
    await state.set_state(Tracking.select_task)
    async with session_factory() as session:
        tasks = await task_repo.list_by_project(session, project_id)
        await session.commit()
    await callback.message.edit_text(
        "Выберите задачу:",
        reply_markup=tasks_for_tracking(tasks, project_id),
    )
    await callback.answer()
