"""ReplyKeyboardMarkup — главное меню и админ-меню"""
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import ReplyKeyboardBuilder


def main_menu(is_admin: bool = False) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="▶️ Начать работу"),
        KeyboardButton(text="📊 Моя статистика"),
    )
    builder.row(
        KeyboardButton(text="📁 Мои проекты"),
        KeyboardButton(text="📝 Записи сегодня"),
    )
    builder.row(
        KeyboardButton(text="📥 Excel-отчёт"),
        KeyboardButton(text="⚙️ Настройки"),
    )
    builder.row(
        KeyboardButton(text="❓ Помощь"),
    )
    if is_admin:
        builder.row(KeyboardButton(text="🛡️ Панель администратора"))
    return builder.as_markup(resize_keyboard=True)


def admin_menu(is_superadmin: bool = False) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="👥 Управление пользователями"),
        KeyboardButton(text="📊 Статистика (все)"),
    )
    builder.row(
        KeyboardButton(text="📥 Экспорт отчётов"),
    )
    if is_superadmin:
        builder.row(KeyboardButton(text="🛡️ Управление админами"))
    builder.row(KeyboardButton(text="← Главное меню"))
    return builder.as_markup(resize_keyboard=True)


def remove_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[],
        resize_keyboard=True,
        remove_keyboard=True,
    )
