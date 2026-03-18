""" ⚙️ Настройки, ❓ Помощь """
import re
from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.filters import IsActive
from bot.keyboards.inline import go_main_menu, settings_notif_keyboard
from bot.states.states import SettingsDailyTime
from config.settings import get_settings
from db.repositories import user as user_repo

router = Router(name="settings")

TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


async def _send_settings(target, user, is_callback: bool):
    text = (
        "⚙️ Настройки — Уведомления\n\n"
        "Включите или отключите типы уведомлений (по умолчанию все выключены):"
    )
    msg = target.message if is_callback else target
    await msg.answer(
        text,
        reply_markup=settings_notif_keyboard(user.notif_settings, user.daily_reminder_at),
    )
    if is_callback:
        await target.answer()


@router.message(IsActive(), F.text == "⚙️ Настройки")
async def settings_menu(message: Message, user):
    await _send_settings(message, user, is_callback=False)


@router.callback_query(F.data == "menu_settings")
async def cb_menu_settings(callback: CallbackQuery, user=None):
    if not user or user.status != "active":
        await callback.answer("Используйте /start")
        return
    await _send_settings(callback, user, is_callback=True)


@router.callback_query(IsActive(), F.data.startswith("notif_toggle:"))
async def settings_notif_toggle(callback: CallbackQuery, user, session_factory):
    key = callback.data.split(":")[1]
    if key not in ("deadline", "early", "monthly", "daily"):
        await callback.answer()
        return
    if not session_factory:
        await callback.answer("Ошибка")
        return
    d = dict(user.notif_settings or {})
    d[key] = not d.get(key, False)
    async with session_factory() as session:
        await user_repo.update_notif_settings(session, user.id, d)
        if key == "daily" and d[key] and not user.daily_reminder_at:
            await user_repo.update_daily_reminder_at(session, user.id, "09:00")
        await session.commit()
    async with session_factory() as session:
        u = await user_repo.get_by_id(session, user.id)
        await session.commit()
    await callback.message.edit_reply_markup(
        reply_markup=settings_notif_keyboard(d, u.daily_reminder_at),
    )
    status = "ВКЛ" if d[key] else "ВЫКЛ"
    await callback.answer(f"{key}: {status}")


@router.callback_query(IsActive(), F.data == "notif_set_daily_time")
async def settings_daily_time_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(SettingsDailyTime.value)
    await callback.message.answer("Введите время напоминания в формате ЧЧ:ММ (например 09:00):")
    await callback.answer()


@router.message(IsActive(), SettingsDailyTime.value, F.text)
async def settings_daily_time_value(message: Message, state: FSMContext, user, session_factory):
    text = (message.text or "").strip()
    m = TIME_RE.match(text)
    if not m:
        await message.answer("Неверный формат. Введите ЧЧ:ММ (например 09:00).")
        return
    h, min = int(m.group(1)), int(m.group(2))
    if h < 0 or h > 23 or min < 0 or min > 59:
        await message.answer("Часы 0–23, минуты 0–59.")
        return
    at = f"{h:02d}:{min:02d}"
    if not session_factory:
        await state.clear()
        return
    async with session_factory() as session:
        await user_repo.update_daily_reminder_at(session, user.id, at)
        await session.commit()
    await state.clear()
    await message.answer(f"Время напоминания установлено: {at}.")


@router.message(IsActive(), F.text == "❓ Помощь")
async def help_btn(message: Message, user):
    from bot.handlers.start import _help_text
    cfg = get_settings()
    await message.answer(_help_text(cfg), reply_markup=go_main_menu())
