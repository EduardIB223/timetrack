""" /start, /menu, /help, главное меню """
from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot.filters import IsActive, IsAdmin, IsPending
from bot.keyboards.inline import go_main_menu, help_menu_button, main_menu_inline
from aiogram.fsm.context import FSMContext
from bot.states.states import Registration
from config.settings import Settings
from db.models import User
from db.repositories import user as user_repo

router = Router(name="start")


def get_settings() -> Settings:
    from config.settings import get_settings as _get
    return _get()


@router.message(CommandStart(), F.text.func(lambda t: t and "/start" in t))
async def cmd_start(message: Message, user: User | None, user_id: int, state: FSMContext, session_factory=None):
    if user is None:
        # ID из .env: если это суперадмин — создаём в БД при отсутствии и показываем меню
        cfg = get_settings()
        if session_factory and user_id == cfg.SUPERADMIN_TG_ID:
            from db.models import UserRole
            from decimal import Decimal
            async with session_factory() as session:
                existing = await user_repo.get_by_id(session, user_id)
                if not existing:
                    await user_repo.create(
                        session,
                        user_id=user_id,
                        full_name=message.from_user.full_name or "Superadmin",
                        email="superadmin@local",
                        username=message.from_user.username,
                    )
                    await user_repo.set_role(session, user_id, UserRole.superadmin)
                    await user_repo.set_approved(session, user_id, Decimal("0"))
                elif existing.status != "active":
                    await user_repo.set_approved(
                        session, user_id, existing.rate_per_hour or Decimal("0")
                    )
                await session.commit()
            async with session_factory() as session:
                user = await user_repo.get_by_id(session, user_id)
            if user:
                await send_main_menu(message, user, session_factory)
                return
        # Обычный новый пользователь — регистрация
        await state.set_state(Registration.name)
        await message.answer(
            "Привет! Добро пожаловать в TimeTrack Bot — систему учёта рабочего времени.\n\n"
            "Для начала работы нужно пройти быструю регистрацию. Введите ваше имя:"
        )
        return
    if user.status == "pending":
        await message.answer(
            "⏳ Заявка отправлена! Ожидайте одобрения от администратора.\n\n"
            "Как только ваш аккаунт будет активирован — вы получите уведомление."
        )
        return
    if user.status == "blocked":
        await message.answer("❌ Ваш аккаунт заблокирован. Обратитесь к администратору.")
        return
    if user.status == "rejected":
        await message.answer(
            "❌ Ваша заявка была отклонена.\n"
            "Если это ошибка — обратитесь в поддержку."
        )
        return
    # ACTIVE or admin
    await send_main_menu(message, user, session_factory)


@router.message(Command("menu"))
async def cmd_menu(message: Message, user: User | None, session_factory=None):
    if not user or user.status != "active" and user.role not in ("admin", "superadmin"):
        await message.answer("Используйте /start для входа.")
        return
    await send_main_menu(message, user, session_factory)


async def _main_menu_text(user: User, session_factory=None) -> str:
    today_str = "0ч 0м"
    if session_factory:
        from services.stats import today_stats
        async with session_factory() as session:
            dur, _, _ = await today_stats(session, user.id, user.timezone)
        today_str = f"{dur // 60}ч {dur % 60}м" if dur else "0ч 0м"
    rate_str = f"{user.rate_per_hour:,.0f} ₽/ч".replace(",", " ") if user.rate_per_hour else "—"
    return (
        f"👋 Привет, {user.full_name.split()[0] if user.full_name else 'друг'}!\n"
        f"Ставка: {rate_str} · Сегодня: {today_str}"
    )


async def get_main_menu_content(user: User, session_factory=None) -> tuple[str, InlineKeyboardMarkup]:
    """Текст и клавиатура полного главного меню (для отображения из трекинга и go_menu)."""
    text = await _main_menu_text(user, session_factory)
    text = f"{text}\n\nВыберите действие:"
    is_admin = user.role in ("admin", "superadmin")
    return text, main_menu_inline(is_admin=is_admin)


async def send_main_menu(message: Message, user: User, session_factory=None):
    text, markup = await get_main_menu_content(user, session_factory)
    await message.answer(text, reply_markup=markup)


def _help_text(cfg) -> str:
    base = (
        "📖 Как пользоваться ботом:\n\n"
        "1. Нажмите ▶️ Начать работу\n"
        "2. Выберите проект и задачу\n"
        "3. Работайте — бот засекает время\n"
        "4. Напишите лд чтобы остановить таймер"
    )
    username = (cfg.SUPPORT_USERNAME or "").strip()
    if username:
        base += f"\n\n📞 Поддержка: {username}"
    return base


@router.message(Command("help"))
async def cmd_help(message: Message):
    cfg = get_settings()
    await message.answer(_help_text(cfg), reply_markup=help_menu_button())


@router.callback_query(F.data == "menu_help")
async def cb_menu_help(callback: CallbackQuery, user: User | None = None):
    if not user or user.status != "active":
        await callback.answer("Используйте /start")
        return
    cfg = get_settings()
    await callback.message.edit_text(_help_text(cfg), reply_markup=help_menu_button())
    await callback.answer()


@router.message(IsPending())
async def pending_any_message(message: Message):
    await message.answer("⏳ Ожидайте одобрения от администратора.")


@router.callback_query(IsPending())
async def pending_any_callback(callback: CallbackQuery):
    await callback.answer("⏳ Ожидайте одобрения от администратора.", show_alert=True)


@router.callback_query(F.data == "go_menu")
async def cb_go_menu(callback: CallbackQuery, user: User | None, session_factory=None):
    if not user or (user.status != "active" and user.role not in ("admin", "superadmin")):
        await callback.answer("Используйте /start")
        return
    text, markup = await get_main_menu_content(user, session_factory)
    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except Exception:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.bot.send_message(
            callback.message.chat.id,
            text,
            reply_markup=markup,
        )
    try:
        await callback.answer()
    except Exception:
        pass  # query is too old / timeout — не крашить бота
