"""InlineKeyboardMarkup — проекты, задачи, действия"""
from uuid import UUID

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def no_projects_keyboard() -> InlineKeyboardMarkup:
    """Экран «У вас пока нет проектов»: Создать проект, Главное меню."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ Создать проект", callback_data="track_new_project"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"),
    )
    return builder.as_markup()


def projects_for_tracking(projects: list, month_year: str | None = None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in projects:
        label = p.name
        if p.deadline:
            from datetime import date
            today = date.today()
            delta = (p.deadline - today).days
            if delta < 0:
                label = f"🔴 {p.name}"
            elif delta <= 3:
                label = f"⚠️ {p.name}"
        builder.row(
            InlineKeyboardButton(text=f"📂 {label}", callback_data=f"track_proj:{p.id}"),
        )
    builder.row(
        InlineKeyboardButton(text="➕ Новый проект", callback_data="track_new_project"),
    )
    builder.row(
        InlineKeyboardButton(text="➕ Добавить запись", callback_data="stats_manual"),
    )
    builder.row(
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="track_back_projects"),
    )
    return builder.as_markup()


def tasks_for_tracking(tasks: list, project_id: UUID) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    status_icons = {
        "open": "🔵", "in_progress": "⚠️", "done": "✅",
        "needs_review": "🔍", "needs_testing": "🧪", "needs_clarification": "❓", "blocked": "🚫",
    }
    for t in tasks:
        icon = status_icons.get(t.status, "🔵")
        label = t.name
        if t.deadline:
            from datetime import date
            today = date.today()
            delta = (t.deadline - today).days
            if delta < 0 and t.status != "done":
                label = f"🔴 {t.name}"
            elif delta <= 3 and t.status != "done":
                label = f"⚠️ {t.name}"
        builder.row(
            InlineKeyboardButton(
                text=f"{icon} {label}",
                callback_data=f"track_task:{t.id}",
            ),
        )
    builder.row(
        InlineKeyboardButton(text="➕ Добавить задачу", callback_data=f"track_add_task:{project_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="← К проектам", callback_data="track_back_to_projects"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"),
    )
    return builder.as_markup()


def skip_deadline_keyboard(callback_prefix: str) -> InlineKeyboardMarkup:
    """Одна кнопка «Пропустить» для шага ввода дедлайна (создание/редактирование проекта или задачи)."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="Пропустить", callback_data=f"{callback_prefix}_skip"),
    )
    return builder.as_markup()


def confirm_start_keyboard(task_id: UUID) -> InlineKeyboardMarkup:
    """Хотите приступить к работе? Приступить / Редактировать задачу."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="▶️ Приступить", callback_data=f"track_confirm_start:{task_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="✏️ Редактировать задачу", callback_data=f"track_edit_task:{task_id}"),
    )
    return builder.as_markup()


def stop_timer_keyboard() -> InlineKeyboardMarkup:
    """Кнопка остановки таймера под сообщением «Таймер запущен»."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⏹ Остановить таймер", callback_data="track_stop_timer"),
    )
    return builder.as_markup()


def confirm_done_buttons(session_id: UUID) -> InlineKeyboardMarkup:
    """Как завершаем задачу: 5 статусов + «Нет, не выполнена»."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Выполнена", callback_data=f"done_yes:{session_id}"),
        InlineKeyboardButton(text="❌ Нет, не выполнена", callback_data=f"done_no:{session_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="🔍 На проверку", callback_data=f"done_status:{session_id}:r"),
        InlineKeyboardButton(text="🧪 На тестирование", callback_data=f"done_status:{session_id}:t"),
    )
    builder.row(
        InlineKeyboardButton(text="❓ Нужно уточнение", callback_data=f"done_status:{session_id}:c"),
        InlineKeyboardButton(text="🚫 Блокер", callback_data=f"done_status:{session_id}:b"),
    )
    return builder.as_markup()


def done_after_keyboard(show_project_done: bool = True) -> InlineKeyboardMarkup:
    """Кнопки после ответа на «Задача выполнена?». «Проект завершён» только если задача отмечена выполненной. Без кнопки «Главное меню» по запросу."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📢 Уведомить администратора о статусе задачи", callback_data="done_notify_task"),
    )
    if show_project_done:
        builder.row(
            InlineKeyboardButton(text="📢 Проект завершён", callback_data="done_notify_project"),
        )
    builder.row(InlineKeyboardButton(text="📂 К проекту", callback_data="done_back_project"))
    return builder.as_markup()


def projects_list_manage(projects: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in projects:
        label = p.name
        if p.deadline:
            from datetime import date
            today = date.today()
            delta = (p.deadline - today).days
            if delta < 0:
                label = f"🔴 {p.name}"
            elif delta <= 3:
                label = f"⚠️ {p.name}"
        builder.row(
            InlineKeyboardButton(text=f"📂 {label}", callback_data=f"proj_open:{p.id}"),
            InlineKeyboardButton(text="⚙️", callback_data=f"proj_settings:{p.id}"),
        )
    builder.row(InlineKeyboardButton(text="➕ Добавить проект", callback_data="proj_add"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    return builder.as_markup()


def project_settings_buttons(project_id: UUID) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"proj_edit:{project_id}"),
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"proj_delete:{project_id}"),
    )
    builder.row(InlineKeyboardButton(text="← К проектам", callback_data="proj_back_list"))
    return builder.as_markup()


def tasks_list_manage(tasks: list, project_id: UUID) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    status_icons = {
        "open": "🔵", "in_progress": "⚠️", "done": "✅",
        "needs_review": "🔍", "needs_testing": "🧪", "needs_clarification": "❓", "blocked": "🚫",
    }
    for t in tasks:
        icon = status_icons.get(t.status, "🔵")
        builder.row(
            InlineKeyboardButton(text=f"{icon} {t.name}", callback_data=f"task_open:{t.id}"),
            InlineKeyboardButton(text="⚙️", callback_data=f"task_settings:{t.id}"),
        )
    builder.row(InlineKeyboardButton(text="➕ Добавить задачу", callback_data=f"task_add:{project_id}"))
    builder.row(InlineKeyboardButton(text="← К проектам", callback_data="task_back_projects"))
    return builder.as_markup()


# Человекочитаемые названия статусов (без «куска кода» в сообщении)
TASK_STATUS_LABELS = {
    "open": "Открыта",
    "in_progress": "В работе",
    "done": "Выполнена",
    "needs_review": "На проверку",
    "needs_testing": "На тестировании",
    "needs_clarification": "Нужно уточнение",
    "blocked": "Блокер",
}


def task_settings_buttons(
    task_id: UUID,
    task_status: str | None = None,
    project_id: UUID | None = None,
    in_settings: bool = False,
) -> InlineKeyboardMarkup:
    """Клавиатура экрана задачи. in_settings=True — экран «Настройки задачи» (⚙️), там показываем «Удалить задачу»."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="▶️ Начать выполнение", callback_data=f"track_confirm_start:{task_id}"),
    )
    if task_status in ("blocked", "needs_review", "needs_testing", "needs_clarification"):
        builder.row(
            InlineKeyboardButton(text="▶️ Вернуть в работу", callback_data=f"task_back_to_work:{task_id}"),
        )
    builder.row(
        InlineKeyboardButton(text="🔄 Сменить статус", callback_data=f"task_change_status:{task_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 История", callback_data=f"task_history:{task_id}"),
    )
    builder.row(InlineKeyboardButton(text="⏰ Добавить запись", callback_data=f"task_manual_entry:{task_id}"))
    if project_id is not None:
        builder.row(InlineKeyboardButton(text="📂 Другие задачи в проекте", callback_data=f"proj_open:{project_id}"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    if in_settings:
        builder.row(InlineKeyboardButton(text="🗑 Удалить задачу", callback_data=f"task_del_ask:{task_id}"))
    return builder.as_markup()


def task_delete_confirm_keyboard(task_id: UUID) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Да, удалить задачу", callback_data=f"task_del_yes:{task_id}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"task_open:{task_id}"),
    )
    return builder.as_markup()


# Статусы для кнопки «Сменить статус»: короткий код (≤64 байт в callback_data), подпись
TASK_STATUS_CHOICES = [
    ("o", "🔵 Открыта"),
    ("i", "⚠️ В работе"),
    ("d", "✅ Выполнена"),
    ("r", "🔍 На проверку"),
    ("t", "🧪 На тестировании"),
    ("c", "❓ Нужно уточнение"),
    ("b", "🚫 Блокер"),
]
TASK_STATUS_CODE_TO_VALUE = {
    "o": "open", "i": "in_progress", "d": "done",
    "r": "needs_review", "t": "needs_testing", "c": "needs_clarification", "b": "blocked",
}


def task_status_select_keyboard(task_id: UUID) -> InlineKeyboardMarkup:
    """Клавиатура выбора нового статуса задачи (короткие коды в callback_data — лимит 64 байта)."""
    builder = InlineKeyboardBuilder()
    for code, label in TASK_STATUS_CHOICES:
        builder.row(
            InlineKeyboardButton(text=label, callback_data=f"tss:{task_id}:{code}"),
        )
    builder.row(InlineKeyboardButton(text="← Назад к задаче", callback_data=f"task_open:{task_id}"))
    return builder.as_markup()


def confirm_registration() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Верно, отправить заявку", callback_data="reg_confirm_yes"),
    )
    builder.row(
        InlineKeyboardButton(text="✏️ Изменить данные", callback_data="reg_confirm_no"),
    )
    return builder.as_markup()


def go_main_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    return builder.as_markup()


def project_created_keyboard(project_id: UUID) -> InlineKeyboardMarkup:
    """После создания проекта: Добавить задачу, Добавить ещё проект, Главное меню."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ Добавить задачу", callback_data=f"task_add:{project_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="➕ Добавить ещё проект", callback_data="proj_add"),
    )
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    return builder.as_markup()


def after_task_add_keyboard(project_id: UUID) -> InlineKeyboardMarkup:
    """После добавления задачи: Добавить ещё задачу, К списку задач, Главное меню."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ Добавить ещё задачу", callback_data=f"task_add:{project_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 К списку задач", callback_data=f"proj_open:{project_id}"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"),
    )
    return builder.as_markup()


def main_menu_inline(is_admin: bool = False) -> InlineKeyboardMarkup:
    """Главное меню — короткие подписи, по одной кнопке в ряд (чтобы текст не обрезался)."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="▶️ Начать работу", callback_data="menu_start"))
    builder.row(InlineKeyboardButton(text="📊 Моя статистика", callback_data="menu_stats"))
    builder.row(InlineKeyboardButton(text="📁 Мои проекты", callback_data="menu_projects"))
    builder.row(InlineKeyboardButton(text="📝 Записи сегодня", callback_data="stats_today"))
    builder.row(InlineKeyboardButton(text="📥 Excel-отчёт", callback_data="stats_excel"))
    builder.row(InlineKeyboardButton(text="⚙️ Настройки", callback_data="menu_settings"))
    builder.row(InlineKeyboardButton(text="❓ Помощь", callback_data="menu_help"))
    if is_admin:
        builder.row(InlineKeyboardButton(text="🛡️ Панель администратора", callback_data="menu_admin"))
    return builder.as_markup()


def admin_panel_inline(is_superadmin: bool = False) -> InlineKeyboardMarkup:
    """Панель администратора — инлайн-кнопки (вход из главного меню)."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⏳ Новые заявки", callback_data="admin_pending"),
        InlineKeyboardButton(text="👥 Все пользователи", callback_data="admin_all_users"),
    )
    builder.row(
        InlineKeyboardButton(text="📊 Статистика (все)", callback_data="admin_stats_all"),
        InlineKeyboardButton(text="📥 Экспорт отчётов", callback_data="admin_export_reports"),
    )
    if is_superadmin:
        builder.row(InlineKeyboardButton(text="🛡️ Управление админами", callback_data="admin_manage"))
    builder.row(InlineKeyboardButton(text="📄 Импорт из MD", callback_data="admin_import_md"))
    builder.row(InlineKeyboardButton(text="📋 Статистика по задачам", callback_data="admin_tasks_stats"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    return builder.as_markup()


def help_menu_button() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    return builder.as_markup()


# Admin
def admin_pending_users(users: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for u in users:
        builder.row(
            InlineKeyboardButton(
                text=f"👤 {u.full_name} (@{u.username or u.id})",
                callback_data=f"admin_user:{u.id}",
            ),
        )
    builder.row(InlineKeyboardButton(text="← Назад", callback_data="admin_back"))
    return builder.as_markup()


def admin_approve_reject(user_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Одобрить", callback_data=f"admin_approve:{user_id}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"admin_reject:{user_id}"),
    )
    return builder.as_markup()


def admin_user_actions(user_id: int, is_blocked: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✏️ Изменить ставку", callback_data=f"admin_set_rate:{user_id}"),
    )
    if is_blocked:
        builder.row(
            InlineKeyboardButton(text="✅ Разблокировать", callback_data=f"admin_unblock:{user_id}"),
        )
    else:
        builder.row(
            InlineKeyboardButton(text="🚫 Заблокировать", callback_data=f"admin_block:{user_id}"),
        )
    builder.row(
        InlineKeyboardButton(text="📊 Статистика", callback_data=f"admin_stats:{user_id}"),
    )
    builder.row(InlineKeyboardButton(text="← Назад", callback_data="admin_users_list"))
    return builder.as_markup()


def admin_list_buttons() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⏳ Новые заявки", callback_data="admin_pending"),
        InlineKeyboardButton(text="👥 Все пользователи", callback_data="admin_all_users"),
    )
    return builder.as_markup()


def admin_all_users_keyboard(users: list) -> InlineKeyboardMarkup:
    """Список всех пользователей для админа (callback admin_user:id)."""
    builder = InlineKeyboardBuilder()
    for u in users:
        builder.row(
            InlineKeyboardButton(
                text=f"{u.full_name} (@{u.username or u.id}) [{u.status}]",
                callback_data=f"admin_user:{u.id}",
            ),
        )
    builder.row(InlineKeyboardButton(text="← Назад", callback_data="admin_back"))
    return builder.as_markup()


def admin_import_users_keyboard(users: list) -> InlineKeyboardMarkup:
    """Выбор пользователя для импорта проектов/задач (callback admin_import_user:id)."""
    builder = InlineKeyboardBuilder()
    for u in users:
        builder.row(
            InlineKeyboardButton(
                text=f"{u.full_name} (@{u.username or u.id})",
                callback_data=f"admin_import_user:{u.id}",
            ),
        )
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="admin_import_cancel"))
    return builder.as_markup()


def admin_import_confirm_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Создать", callback_data="admin_import_confirm_yes"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="admin_import_confirm_no"),
    )
    return builder.as_markup()


def admin_tasks_stats_users_keyboard(users: list) -> InlineKeyboardMarkup:
    """Выбор пользователя для просмотра статистики по задачам."""
    builder = InlineKeyboardBuilder()
    for u in users:
        builder.row(
            InlineKeyboardButton(
                text=f"{u.full_name} (@{u.username or u.id})",
                callback_data=f"admin_tasks_user:{u.id}",
            ),
        )
    builder.row(InlineKeyboardButton(text="← Назад", callback_data="admin_back"))
    return builder.as_markup()


SYSTEM_ADMIN_ID = 639968191  # Не показываем «Снять права» для системного админа


def admin_manage_admins(admins: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ Назначить администратора", callback_data="admin_add_admin"),
    )
    builder.row(
        InlineKeyboardButton(text="👑 Назначить суперадмина", callback_data="admin_add_superadmin"),
    )
    for a in admins:
        if a.id == SYSTEM_ADMIN_ID:
            continue
        label = f"@{a.username}" if a.username else (a.full_name or str(a.id))
        builder.row(
            InlineKeyboardButton(text=f"➖ Снять права с {label}", callback_data=f"admin_revoke_id:{a.id}"),
        )
    builder.row(
        InlineKeyboardButton(text="➖ Снять права (по @username)", callback_data="admin_remove_admin"),
    )
    return builder.as_markup()


def stats_buttons() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📝 Записи сегодня", callback_data="stats_today"),
        InlineKeyboardButton(text="📥 Excel-отчёт", callback_data="stats_excel"),
    )
    builder.row(InlineKeyboardButton(text="⏰ Добавить запись вручную", callback_data="stats_manual"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    return builder.as_markup()


def manual_projects_keyboard(projects: list) -> InlineKeyboardMarkup:
    """Для ручного ввода записи — выбор проекта (callback manual_proj:id)."""
    builder = InlineKeyboardBuilder()
    for p in projects:
        builder.row(
            InlineKeyboardButton(text=f"📂 {p.name}", callback_data=f"manual_proj:{p.id}"),
        )
    builder.row(InlineKeyboardButton(text="← Отмена", callback_data="manual_cancel"))
    return builder.as_markup()


def manual_tasks_keyboard(tasks: list, project_id: UUID) -> InlineKeyboardMarkup:
    """Для ручного ввода — выбор задачи (callback manual_task:id)."""
    builder = InlineKeyboardBuilder()
    for t in tasks:
        builder.row(
            InlineKeyboardButton(text=t.name, callback_data=f"manual_task:{t.id}"),
        )
    builder.row(InlineKeyboardButton(text="← К проектам", callback_data="manual_back_projects"))
    return builder.as_markup()


def settings_notif_keyboard(notif_settings: dict | None, daily_reminder_at: str | None = None) -> InlineKeyboardMarkup:
    """Клавиатура переключения уведомлений. notif_settings: {deadline, early, monthly, daily}."""
    d = notif_settings or {}
    labels = [
        ("deadline", "⚠️ Дедлайн истёк"),
        ("early", "🚀 Закрыто раньше срока"),
        ("monthly", "🎉 Итог месяца + Excel"),
        ("daily", "📅 Напоминание начать работу"),
    ]
    builder = InlineKeyboardBuilder()
    for key, label in labels:
        on = d.get(key, False)
        status = "ВКЛ" if on else "ВЫКЛ"
        text = f"{label}: {status}"
        if key == "daily" and on and daily_reminder_at:
            text += f" ({daily_reminder_at})"
        builder.row(
            InlineKeyboardButton(
                text=text,
                callback_data=f"notif_toggle:{key}",
            ),
        )
    if d.get("daily"):
        builder.row(
            InlineKeyboardButton(text="🕐 Изменить время напоминания", callback_data="notif_set_daily_time"),
        )
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    return builder.as_markup()


def today_records_keyboard(session_labels: list[tuple[UUID, str]]) -> InlineKeyboardMarkup:
    """Клавиатура для «Записи сегодня»: Удалить/Редактировать на запись, Добавить запись, Главное меню."""
    builder = InlineKeyboardBuilder()
    for session_id, label in session_labels:
        builder.row(
            InlineKeyboardButton(
                text=f"🗑 {label}",
                callback_data=f"session_delete:{session_id}",
            ),
            InlineKeyboardButton(
                text="✏️ Редактировать",
                callback_data=f"session_edit:{session_id}",
            ),
        )
    builder.row(InlineKeyboardButton(text="➕ Добавить запись", callback_data="stats_manual"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="go_menu"))
    return builder.as_markup()


def session_delete_confirm_keyboard(session_id: UUID) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Удалить", callback_data=f"session_delete_yes:{session_id}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="go_menu"),
    )
    return builder.as_markup()


def session_edit_confirm_keyboard(session_id: UUID) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Сохранить", callback_data=f"session_edit_yes:{session_id}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="go_menu"),
    )
    return builder.as_markup()


def manual_confirm_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Сохранить", callback_data="manual_confirm_yes"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="manual_confirm_no"),
    )
    return builder.as_markup()
