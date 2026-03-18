"""FSM StatesGroup для всех сценариев"""
from aiogram.fsm.state import State, StatesGroup


class Registration(StatesGroup):
    name = State()
    email = State()
    confirm = State()


class Tracking(StatesGroup):
    select_project = State()
    select_task = State()
    confirm_start = State()
    active = State()
    confirm_done = State()


class ManualEntry(StatesGroup):
    select_project = State()
    select_task = State()
    input_date = State()
    input_time = State()
    confirm = State()


class SessionEdit(StatesGroup):
    """Редактирование существующей записи времени."""
    input_date = State()
    input_time = State()
    confirm = State()


class ProjectCreate(StatesGroup):
    name = State()
    hour_quota = State()
    deadline = State()


class ProjectEdit(StatesGroup):
    name = State()
    hour_quota = State()
    deadline = State()


class TaskCreate(StatesGroup):
    name = State()
    hour_quota = State()
    deadline = State()


class AdminActions(StatesGroup):
    set_rate = State()
    reject_reason = State()
    add_admin = State()
    add_superadmin = State()
    remove_admin = State()
    import_md_wait_file = State()
    import_md_wait_user = State()
    import_md_confirm = State()


class SettingsDailyTime(StatesGroup):
    value = State()
