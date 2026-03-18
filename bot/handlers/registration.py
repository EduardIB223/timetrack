""" Регистрация: имя → email → подтверждение → заявка """
import re
from decimal import Decimal

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import CallbackQuery, Message

from bot.keyboards.inline import admin_approve_reject, confirm_registration
from bot.states.states import Registration
from db.repositories import user as user_repo

router = Router(name="registration")

EMAIL_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")


async def start_registration(message: Message, user_id: int):
    from db.session import create_engine_and_factory
    from config.settings import get_settings
    cfg = get_settings()
    _, session_factory = create_engine_and_factory(cfg.DATABASE_URL)
    async with session_factory() as session:
        existing = await user_repo.get_by_id(session, user_id)
        await session.commit()
    if existing:
        if existing.status == "pending":
            await message.answer(
                "⏳ Заявка уже отправлена. Ожидайте одобрения от администратора."
            )
        return
    await message.answer(
        "Привет! Добро пожаловать в TimeTrack Bot — систему учёта рабочего времени.\n\n"
        "Для начала работы нужно пройти быструю регистрацию. Введите ваше имя:"
    )
    return


@router.message(Registration.name, F.text)
async def reg_name(message: Message, state: FSMContext, user: None):
    if user is not None:
        return
    name = (message.text or "").strip()
    if not name or len(name) < 2:
        await message.answer("Введите корректное имя (минимум 2 символа).")
        return
    await state.update_data(reg_name=name)
    await state.set_state(Registration.email)
    await message.answer(f"Отлично, {name.split()[0]}! Теперь введите ваш рабочий email:")


@router.message(Registration.email, F.text)
async def reg_email(message: Message, state: FSMContext, user: None):
    if user is not None:
        return
    email = (message.text or "").strip().lower()
    if not EMAIL_RE.match(email):
        await message.answer("Введите корректный email.")
        return
    await state.update_data(reg_email=email)
    await state.set_state(Registration.confirm)
    data = await state.get_data()
    name = data.get("reg_name", "")
    await message.answer(
        "Проверьте данные:\n"
        f"👤 Имя: {name}\n"
        f"📧 Email: {email}\n\n"
        "Всё верно?",
        reply_markup=confirm_registration(),
    )


@router.callback_query(Registration.confirm, F.data == "reg_confirm_yes")
async def reg_confirm_yes(callback: CallbackQuery, state: FSMContext, user: None):
    if user is not None:
        await callback.answer()
        return
    data = await state.get_data()
    name = data.get("reg_name", "")
    email = data.get("reg_email", "")
    if not name or not email:
        await callback.answer("Ошибка данных. Начните с /start")
        await state.clear()
        return
    user_id = callback.from_user.id if callback.from_user else 0
    username = callback.from_user.username if callback.from_user else None
    from db.session import create_engine_and_factory
    from config.settings import get_settings
    cfg = get_settings()
    _, session_factory = create_engine_and_factory(cfg.DATABASE_URL)
    async with session_factory() as session:
        await user_repo.create(
            session,
            user_id=user_id,
            full_name=name,
            email=email,
            username=username,
        )
        await session.commit()
        admins = await user_repo.list_admins(session)
    for admin in admins:
        if admin.status != "active":
            continue
        try:
            username_str = f"@{username}" if username else "—"
            await callback.bot.send_message(
                admin.id,
                f"👤 <b>Новая заявка на регистрацию</b>\n\n"
                f"Имя: {name}\nEmail: {email}\nUsername: {username_str}\n\n"
                "Используйте панель администратора для одобрения или отклонения.",
                parse_mode="HTML",
                reply_markup=admin_approve_reject(user_id),
            )
        except Exception:
            pass
    await state.clear()
    await callback.message.edit_text(
        "⏳ Заявка отправлена! Ожидайте одобрения от администратора.\n\n"
        "Как только ваш аккаунт будет активирован — вы получите уведомление."
    )
    await callback.answer()


@router.callback_query(Registration.confirm, F.data == "reg_confirm_no")
async def reg_confirm_no(callback: CallbackQuery, state: FSMContext):
    await state.set_state(Registration.name)
    await callback.message.edit_text("Введите ваше имя заново:")
    await callback.answer()
