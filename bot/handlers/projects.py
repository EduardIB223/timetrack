""" 📁 Мои проекты: список, настройки, добавление проекта и задач """
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.filters import IsActive
from bot.keyboards.inline import (
    after_task_add_keyboard,
    go_main_menu,
    project_created_keyboard,
    project_settings_buttons,
    projects_list_manage,
    skip_deadline_keyboard,
    tasks_list_manage,
    task_settings_buttons,
    task_status_select_keyboard,
    task_delete_confirm_keyboard,
    TASK_STATUS_LABELS,
)
from bot.states.states import ProjectCreate, ProjectEdit, TaskCreate
from db.models import User
from db.repositories import project as project_repo
from db.repositories import task as task_repo
from db.repositories import time_session as ts_repo

router = Router(name="projects")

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


def _parse_time_range(s: str) -> tuple[datetime | None, datetime | None]:
    # "09:30 - 13:45"
    s = (s or "").strip()
    if "-" not in s:
        return None, None
    a, b = s.split("-", 1)
    a, b = a.strip(), b.strip()
    try:
        from datetime import datetime
        t1 = datetime.strptime(a, "%H:%M").time()
        t2 = datetime.strptime(b, "%H:%M").time()
        return t1, t2
    except ValueError:
        return None, None


async def _do_list_projects(target, user: User, session_factory, is_callback: bool):
    if not session_factory:
        if is_callback:
            await target.answer("Ошибка конфигурации.")
        else:
            await target.answer("Ошибка конфигурации.")
        return
    async with session_factory() as session:
        projects = await project_repo.list_by_user(session, user.id, None)
        await session.commit()
    msg = target.message if is_callback else target
    await msg.answer(
        "📁 Мои проекты\n\nВыберите проект:",
        reply_markup=projects_list_manage(projects),
    )
    if is_callback:
        await target.answer()


# Кнопка «📁 Мои проекты»
@router.message(IsActive(), F.text == "📁 Мои проекты")
async def list_projects(message: Message, user: User, session_factory):
    await _do_list_projects(message, user, session_factory, is_callback=False)


@router.callback_query(F.data == "menu_projects")
async def cb_menu_projects(callback: CallbackQuery, user: User | None, session_factory=None):
    if not user or user.status != "active":
        await callback.answer("Используйте /start")
        return
    await _do_list_projects(callback, user, session_factory, is_callback=True)


@router.callback_query(F.data.startswith("proj_open:"))
async def proj_open(callback: CallbackQuery, user: User, session_factory):
    project_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Не найден")
            return
        tasks = await task_repo.list_by_project(session, project_id)
        # Считаем потраченные часы по проекту (через задачи)
        total_min = 0
        for t in tasks:
            sessions = await ts_repo.list_by_task(session, t.id)
            total_min += sum(s.duration_min or 0 for s in sessions)
        await session.commit()
    quota_str = f"{project.hour_quota}ч" if project.hour_quota else "—"
    spent_str = f"{total_min // 60}ч {total_min % 60}м"
    deadline_str = project.deadline.strftime(DATE_FMT) if project.deadline else "—"
    await callback.message.edit_text(
        f"📂 {project.name} — Задачи\n\n"
        f"Прогресс квоты: {spent_str} / {quota_str}\n"
        f"Дедлайн: {deadline_str}",
        reply_markup=tasks_list_manage(tasks, project_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("proj_settings:"))
async def proj_settings(callback: CallbackQuery, user: User, session_factory):
    project_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Не найден")
            return
        tasks = await task_repo.list_by_project(session, project_id)
        total_min = 0
        for t in tasks:
            sessions = await ts_repo.list_by_task(session, t.id)
            total_min += sum(s.duration_min or 0 for s in sessions)
        await session.commit()
    quota_str = f"{project.hour_quota}ч" if project.hour_quota else "—"
    spent_str = f"{total_min // 60}ч {total_min % 60}м"
    deadline_str = project.deadline.strftime(DATE_FMT) if project.deadline else "—"
    await callback.message.edit_text(
        f"⚙️ Настройки проекта\n{project.name}\n\n"
        f"Часов выделено: {quota_str}\n"
        f"Потрачено: {spent_str}\n"
        f"Дедлайн: {deadline_str}",
        reply_markup=project_settings_buttons(project_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("proj_edit:"))
async def proj_edit_start(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    project_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Не найден")
            return
        await session.commit()
    await state.update_data(edit_project_id=str(project_id))
    await state.set_state(ProjectEdit.name)
    await callback.message.answer(
        f"Редактирование проекта «{project.name}». Введите новое название (или — чтобы оставить):"
    )
    await callback.answer()


@router.message(ProjectEdit.name, F.text)
async def proj_edit_name(message: Message, state: FSMContext, user: User):
    name = (message.text or "").strip()
    if name == "—":
        name = None  # оставить текущее
    await state.update_data(edit_proj_name=name)
    await state.set_state(ProjectEdit.hour_quota)
    await message.answer("Квота часов (число или — чтобы оставить):")


@router.message(ProjectEdit.hour_quota, F.text)
async def proj_edit_quota(message: Message, state: FSMContext, user: User):
    text = (message.text or "").strip().lower()
    if text == "—":
        await state.update_data(edit_proj_quota=None)
    else:
        try:
            q = Decimal(text.replace(",", "."))
            if q < 0:
                raise ValueError("negative")
            await state.update_data(edit_proj_quota=float(q))
        except Exception:
            await message.answer("Введите число или —.")
            return
    await state.set_state(ProjectEdit.deadline)
    await message.answer(
        "Дедлайн (ДД.ММ.ГГГГ или «Пропустить»):",
        reply_markup=skip_deadline_keyboard("proj_edit_deadline"),
    )


SKIP_DEADLINE_VALUES = ("—", "пропустить", "пропустит", "-", "")


@router.message(ProjectEdit.deadline, F.text)
async def proj_edit_deadline(message: Message, state: FSMContext, user: User, session_factory):
    text = (message.text or "").strip().lower()
    deadline = None
    if text not in SKIP_DEADLINE_VALUES:
        try:
            deadline = datetime.strptime(text, "%d.%m.%Y").date()
        except ValueError:
            await message.answer("Формат ДД.ММ.ГГГГ или «Пропустить».")
            return
    data = await state.get_data()
    project_id = UUID(data["edit_project_id"])
    name = data.get("edit_proj_name")
    quota = data.get("edit_proj_quota")
    if quota is not None:
        quota = Decimal(str(quota))
    if not session_factory:
        await state.clear()
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await message.answer("Проект не найден.")
            await state.clear()
            return
        if name is not None:
            project.name = name.strip()
        if quota is not None:
            project.hour_quota = quota
        if text not in SKIP_DEADLINE_VALUES:
            project.deadline = deadline
        else:
            project.deadline = None
        await session.commit()
    await state.clear()
    await message.answer("Проект обновлён.")


@router.callback_query(ProjectEdit.deadline, F.data == "proj_edit_deadline_skip")
async def proj_edit_deadline_skip_cb(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    """Пропуск дедлайна при редактировании проекта — кнопка «Пропустить»."""
    data = await state.get_data()
    project_id = UUID(data["edit_project_id"])
    name = data.get("edit_proj_name")
    quota = data.get("edit_proj_quota")
    if quota is not None:
        quota = Decimal(str(quota))
    if not session_factory:
        await callback.answer("Ошибка конфигурации.")
        await state.clear()
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Проект не найден.")
            await state.clear()
            return
        if name is not None:
            project.name = name.strip()
        if quota is not None:
            project.hour_quota = quota
        project.deadline = None
        await session.commit()
    await state.clear()
    await callback.message.edit_text("Проект обновлён.")
    await callback.answer()


@router.callback_query(F.data.startswith("proj_delete:"))
async def proj_delete_confirm(callback: CallbackQuery, user: User, session_factory):
    project_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Не найден")
            return
        await session.commit()
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"proj_delete_yes:{project_id}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="proj_back_list"),
    )
    await callback.message.edit_text(
        f"Удалить проект «{project.name}»? Все задачи и записи по нему будут удалены.",
        reply_markup=builder.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("proj_delete_yes:"))
async def proj_delete_yes(callback: CallbackQuery, user: User, session_factory):
    project_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Не найден")
            return
        await project_repo.delete(session, project_id)
        await session.commit()
    await callback.message.edit_text("Проект удалён.")
    await callback.answer()


@router.callback_query(F.data == "proj_back_list")
async def proj_back_list(callback: CallbackQuery, user: User, session_factory):
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        projects = await project_repo.list_by_user(session, user.id, None)
        await session.commit()
    await callback.message.edit_text(
        "📁 Мои проекты\n\nВыберите проект:",
        reply_markup=projects_list_manage(projects),
    )
    await callback.answer()


# Добавить проект
@router.callback_query(F.data == "proj_add")
async def proj_add_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ProjectCreate.name)
    await callback.message.answer("Введите название проекта:")
    await callback.answer()


@router.message(ProjectCreate.name, F.text)
async def proj_add_name(message: Message, state: FSMContext, user: User):
    name = (message.text or "").strip()
    if not name:
        await message.answer("Введите название.")
        return
    await state.update_data(proj_name=name)
    await state.set_state(ProjectCreate.hour_quota)
    await message.answer("Квота часов на проект (число или «Пропустить»):")


@router.message(ProjectCreate.hour_quota, F.text)
async def proj_add_quota(message: Message, state: FSMContext, user: User):
    text = (message.text or "").strip().lower()
    if text in ("пропустить", "пропустить →", "-", ""):
        await state.update_data(proj_hour_quota=None)
    else:
        try:
            q = Decimal(text.replace(",", "."))
            if q < 0:
                raise ValueError("negative")
            await state.update_data(proj_hour_quota=float(q))
        except Exception:
            await message.answer("Введите число или «Пропустить».")
            return
    await state.set_state(ProjectCreate.deadline)
    await message.answer(
        "Дедлайн проекта (ДД.ММ.ГГГГ или «Пропустить»):",
        reply_markup=skip_deadline_keyboard("proj_deadline"),
    )


@router.message(ProjectCreate.deadline, F.text)
async def proj_add_deadline(message: Message, state: FSMContext, user: User, session_factory):
    text = (message.text or "").strip().lower()
    deadline = None
    if text not in ("пропустить", "пропустить →", "пропустит", "-", ""):
        try:
            deadline = datetime.strptime(text, "%d.%m.%Y").date()
        except ValueError:
            await message.answer("Формат: ДД.ММ.ГГГГ или «Пропустить».")
            return
    data = await state.get_data()
    name = data.get("proj_name", "")
    hour_quota = data.get("proj_hour_quota")
    if hour_quota is not None:
        hour_quota = Decimal(str(hour_quota))
    if not session_factory:
        await message.answer("Ошибка конфигурации.")
        await state.clear()
        return
    async with session_factory() as session:
        project = await project_repo.create(
            session,
            user_id=user.id,
            name=name,
            hour_quota=hour_quota,
            deadline=deadline,
        )
        await session.commit()
    await state.clear()
    await message.answer(
        f"Проект «{project.name}» создан. Добавить задачу?",
        reply_markup=project_created_keyboard(project.id),
    )


@router.callback_query(ProjectCreate.deadline, F.data == "proj_deadline_skip")
async def proj_deadline_skip_cb(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    """Пропуск дедлайна при создании проекта — кнопка «Пропустить»."""
    data = await state.get_data()
    name = data.get("proj_name", "")
    hour_quota = data.get("proj_hour_quota")
    if hour_quota is not None:
        hour_quota = Decimal(str(hour_quota))
    if not session_factory:
        await callback.answer("Ошибка конфигурации.")
        await state.clear()
        return
    async with session_factory() as session:
        project = await project_repo.create(
            session,
            user_id=user.id,
            name=name,
            hour_quota=hour_quota,
            deadline=None,
        )
        await session.commit()
    await state.clear()
    await callback.message.edit_text(
        f"Проект «{project.name}» создан. Добавить задачу?",
        reply_markup=project_created_keyboard(project.id),
    )
    await callback.answer()


# Задачи: добавить задачу
@router.callback_query(F.data.startswith("task_add:"))
async def task_add_start(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    project_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Не найден")
            return
        await session.commit()
    await state.update_data(task_project_id=str(project_id))
    await state.set_state(TaskCreate.name)
    await callback.message.answer("Введите название задачи:")
    await callback.answer()


@router.message(TaskCreate.name, F.text)
async def task_add_name(message: Message, state: FSMContext, user: User, session_factory):
    name = (message.text or "").strip()
    if not name:
        await message.answer("Введите название.")
        return
    await state.update_data(task_name=name)
    await state.set_state(TaskCreate.hour_quota)
    data = await state.get_data()
    project_id = UUID(data["task_project_id"])
    quota_line = ""
    if session_factory:
        async with session_factory() as session:
            project = await project_repo.get_by_id(session, project_id)
            if project and project.user_id == user.id:
                tasks = await task_repo.list_by_project(session, project_id)
                total_hr = float(project.hour_quota or 0)
                used_hr = sum(float(t.hour_quota or 0) for t in tasks)
                remainder = total_hr - used_hr
                quota_line = f" В проекте всего: {total_hr:.0f} ч, остаток: {remainder:.0f} ч."
            await session.commit()
    await message.answer(
        f"Квота часов на задачу (число или «Пропустить»).{quota_line}"
    )


@router.message(TaskCreate.hour_quota, F.text)
async def task_add_quota(message: Message, state: FSMContext, user: User, session_factory):
    text = (message.text or "").strip().lower()
    if text in ("пропустить", "-", ""):
        await state.update_data(task_hour_quota=None)
    else:
        try:
            q = Decimal(text.replace(",", "."))
            if q < 0:
                raise ValueError("negative")
            await state.update_data(task_hour_quota=float(q))
        except Exception:
            await message.answer("Введите число или «Пропустить».")
            return
    await state.set_state(TaskCreate.deadline)
    data = await state.get_data()
    project_id = UUID(data["task_project_id"])
    deadline_line = ""
    if session_factory:
        async with session_factory() as session:
            project = await project_repo.get_by_id(session, project_id)
            if project and project.user_id == user.id:
                if project.deadline:
                    deadline_line = f" Дедлайн проекта: {project.deadline.strftime(DATE_FMT)}."
                else:
                    deadline_line = " Дедлайн проекта: не задан."
            await session.commit()
    await message.answer(
        f"Дедлайн задачи (ДД.ММ.ГГГГ или «Пропустить»).{deadline_line}",
        reply_markup=skip_deadline_keyboard("task_deadline"),
    )


@router.message(TaskCreate.deadline, F.text)
async def task_add_deadline(message: Message, state: FSMContext, user: User, session_factory):
    text = (message.text or "").strip().lower()
    deadline = None
    if text not in ("пропустить", "пропустит", "-", ""):
        try:
            deadline = datetime.strptime(text, "%d.%m.%Y").date()
        except ValueError:
            await message.answer("Формат: ДД.ММ.ГГГГ или «Пропустить».")
            return
    data = await state.get_data()
    project_id = UUID(data["task_project_id"])
    name = data.get("task_name", "")
    hour_quota = data.get("task_hour_quota")
    if hour_quota is not None:
        hour_quota = Decimal(str(hour_quota))
    if not session_factory:
        await message.answer("Ошибка конфигурации.")
        await state.clear()
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await message.answer("Проект не найден.")
            await state.clear()
            return
        # Валидация квоты задачи vs квота проекта
        if project.hour_quota and hour_quota:
            tasks = await task_repo.list_by_project(session, project_id)
            used = sum((t.hour_quota or 0) for t in tasks)
            if float(used) + float(hour_quota) > float(project.hour_quota):
                await message.answer(
                    f"Квота задач не может превышать квоту проекта. "
                    f"Остаток: {float(project.hour_quota) - float(used)} ч."
                )
                return
        await task_repo.create(
            session,
            project_id=project_id,
            name=name,
            hour_quota=hour_quota,
            deadline=deadline,
        )
        await session.commit()
    await state.clear()
    await message.answer(
        f"Задача «{name}» добавлена. Выберите действие:",
        reply_markup=after_task_add_keyboard(project_id),
    )


@router.callback_query(TaskCreate.deadline, F.data == "task_deadline_skip")
async def task_deadline_skip_cb(callback: CallbackQuery, state: FSMContext, user: User, session_factory):
    """Пропуск дедлайна при создании задачи — кнопка «Пропустить»."""
    data = await state.get_data()
    project_id = UUID(data["task_project_id"])
    name = data.get("task_name", "")
    hour_quota = data.get("task_hour_quota")
    if hour_quota is not None:
        hour_quota = Decimal(str(hour_quota))
    if not session_factory:
        await callback.answer("Ошибка конфигурации.")
        await state.clear()
        return
    async with session_factory() as session:
        project = await project_repo.get_by_id(session, project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Проект не найден.")
            await state.clear()
            return
        await task_repo.create(
            session,
            project_id=project_id,
            name=name,
            hour_quota=hour_quota,
            deadline=None,
        )
        await session.commit()
    await state.clear()
    await callback.message.edit_text(
        f"Задача «{name}» добавлена. Выберите действие:",
        reply_markup=after_task_add_keyboard(project_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("task_change_status:"))
async def task_change_status(callback: CallbackQuery, user: User, session_factory):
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
    status_label = TASK_STATUS_LABELS.get(task.status, task.status)
    await callback.message.edit_text(
        f"Задача: {task.name}\nТекущий статус: {status_label}\n\nВыберите новый статус:",
        reply_markup=task_status_select_keyboard(task_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("tss:"))
async def task_set_status(callback: CallbackQuery, user: User, session_factory):
    """Обработчик смены статуса (callback_data: tss:task_id:code — короткий префикс и код из-за лимита 64 байта)."""
    from bot.keyboards.inline import TASK_STATUS_CODE_TO_VALUE
    parts = callback.data.split(":", 2)
    if len(parts) != 3:
        await callback.answer("Ошибка")
        return
    task_id = UUID(parts[1])
    code = parts[2]
    status_value = TASK_STATUS_CODE_TO_VALUE.get(code)
    if not status_value:
        await callback.answer("Неизвестный статус")
        return
    from db.models import TaskStatus
    status_enum = getattr(TaskStatus, status_value, None)
    if not status_enum:
        await callback.answer("Неизвестный статус")
        return
    if not session_factory:
        await callback.answer("Ошибка")
        return
    task_name = ""
    project_id = None
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Задача не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        task_name = task.name
        project_id = task.project_id
        from datetime import datetime, timezone
        completed_at = datetime.now(timezone.utc) if status_value == "done" else None
        await task_repo.set_status(session, task_id, status_enum, completed_at=completed_at)
        await session.commit()
    label = TASK_STATUS_LABELS.get(status_value, status_value)
    project_id = task.project_id if task else None
    await callback.message.edit_text(
        f"Задача: {task_name}\nСтатус изменён на: {label}",
        reply_markup=task_settings_buttons(task_id, task_status=status_value, project_id=project_id),
    )
    await callback.answer()


def _format_task_time(total_min: int) -> str:
    if total_min <= 0:
        return "0м"
    h, m = total_min // 60, total_min % 60
    if h:
        return f"{h}ч {m}м"
    return f"{m}м"


@router.callback_query(F.data.startswith("task_open:"))
async def task_open(callback: CallbackQuery, user: User, session_factory):
    task_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        sessions = await ts_repo.list_by_task(session, task_id)
        total_min = sum(s.duration_min or 0 for s in sessions)
        await session.commit()
    status_label = TASK_STATUS_LABELS.get(task.status, task.status)
    time_str = _format_task_time(total_min)
    await callback.message.edit_text(
        f"Задача: {task.name}\n"
        f"Статус: {status_label}\n"
        f"Суммарно по задаче: {time_str}\n\n"
        "Используйте кнопки ниже.",
        reply_markup=task_settings_buttons(task_id, task_status=task.status, project_id=project.id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("task_settings:"))
async def task_settings(callback: CallbackQuery, user: User, session_factory):
    """Экран «Настройки задачи» (⚙️): здесь кнопка «Удалить задачу»."""
    task_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        sessions = await ts_repo.list_by_task(session, task_id)
        total_min = sum(s.duration_min or 0 for s in sessions)
        await session.commit()
    status_label = TASK_STATUS_LABELS.get(task.status, task.status)
    await callback.message.edit_text(
        f"⚙️ Задача: {task.name}\n"
        f"Потрачено: {total_min // 60}ч {total_min % 60}м\n"
        f"Статус: {status_label}",
        reply_markup=task_settings_buttons(task_id, task_status=task.status, project_id=project.id, in_settings=True),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("task_back_to_work:"))
async def task_back_to_work(callback: CallbackQuery, user: User, session_factory):
    """Вернуть задачу в работу (снять блокер и т.п.)."""
    task_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    from db.models import TaskStatus
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Задача не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        await task_repo.set_status(session, task_id, TaskStatus.in_progress, completed_at=None)
        await session.commit()
    await callback.answer("Задача возвращена в работу.")
    await callback.message.edit_text(
        f"⚙️ Задача: {task.name}\nСтатус: В работе\nИспользуйте кнопки ниже.",
        reply_markup=task_settings_buttons(task_id, task_status="in_progress", project_id=project.id),
    )


@router.callback_query(F.data.startswith("task_history:"))
async def task_history(callback: CallbackQuery, user: User, session_factory):
    task_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        sessions = await ts_repo.list_by_task(session, task_id)
        await session.commit()
    from services.stats import format_duration, format_money
    total_min = sum(s.duration_min or 0 for s in sessions)
    total_amount = sum((s.amount or Decimal("0")) for s in sessions)
    lines = [f"📋 История задачи: {task.name}\n"]
    for i, s in enumerate(sessions, 1):
        start_str = s.started_at.strftime("%d.%m %H:%M") if s.started_at else "—"
        end_str = s.ended_at.strftime("%H:%M") if s.ended_at else "—"
        typ = "✏️" if s.is_manual else "🤖"
        dur = format_duration(s.duration_min or 0)
        amt = format_money(s.amount or 0)
        lines.append(f"{i}. {start_str} — {end_str} · {dur} · {amt} {typ}")
    lines.append(f"\nИтого: {format_duration(total_min)} · {format_money(total_amount)}")
    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=task_settings_buttons(task_id, task_status=task.status, project_id=project.id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("task_del_ask:"))
async def task_delete_ask(callback: CallbackQuery, user: User, session_factory):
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
    await callback.message.edit_text(
        f"Удалить задачу «{task.name}»? Все записи времени по ней будут удалены.",
        reply_markup=task_delete_confirm_keyboard(task_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("task_del_yes:"))
async def task_delete_yes(callback: CallbackQuery, user: User, session_factory):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    task_id = UUID(callback.data.split(":")[1])
    if not session_factory:
        await callback.answer("Ошибка")
        return
    project_id = None
    async with session_factory() as session:
        task = await task_repo.get_by_id(session, task_id)
        if not task:
            await callback.answer("Задача не найдена")
            return
        project = await project_repo.get_by_id(session, task.project_id)
        if not project or project.user_id != user.id:
            await callback.answer("Доступ запрещён")
            return
        project_id = task.project_id
        await task_repo.delete(session, task_id)
        await session.commit()
    await callback.message.edit_text("Задача удалена.")
    if project_id:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📂 К проекту", callback_data=f"proj_open:{project_id}")],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu")],
        ])
    else:
        kb = go_main_menu()
    await callback.message.answer("Выберите действие:", reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data == "task_back_projects")
async def task_back_projects(callback: CallbackQuery, user: User, session_factory=None):
    await proj_back_list(callback, user, session_factory)


@router.callback_query(F.data.startswith("task_back_tasks"))
async def task_back_tasks(callback: CallbackQuery, user: User, session_factory=None):
    await callback.answer("Назад к списку проектов.")
    await proj_back_list(callback, user, session_factory)
