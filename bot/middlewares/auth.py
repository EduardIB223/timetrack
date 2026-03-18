"""Middleware: load user from DB, inject into handler data. PENDING — только /start и /help."""
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from db.repositories import user as user_repo


def _get_message_for_reply(event: TelegramObject) -> Message | None:
    """Сообщение, в чат которого можно отправить ответ (Message или CallbackQuery.message)."""
    if isinstance(event, Message):
        return event
    if isinstance(event, CallbackQuery) and event.message:
        return event.message
    return None


def _is_start_or_help(event: TelegramObject) -> bool:
    """Проверка: это /start или /help (для PENDING разрешены только они)."""
    msg = _get_message_for_reply(event)
    if msg and getattr(msg, "text", None) and msg.text:
        t = msg.text.strip().lower().split()[0]
        return t in ("/start", "/help")
    return False


class AuthMiddleware(BaseMiddleware):
    """Loads user by telegram user_id and adds to data['user'].
    Для пользователей в статусе PENDING обрабатываются только /start и /help.
    В aiogram 3 event — это Message или CallbackQuery, а не Update.
    """

    def __init__(self, session_factory):
        self.session_factory = session_factory

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        data["session_factory"] = self.session_factory
        user_id = None
        if isinstance(event, Message) and event.from_user:
            user_id = event.from_user.id
        elif isinstance(event, CallbackQuery) and event.from_user:
            user_id = event.from_user.id

        if user_id is None:
            msg = _get_message_for_reply(event)
            if msg and getattr(msg, "text", None):
                if (msg.text or "").strip().lower().split()[0] not in ("/start", "/help"):
                    await msg.answer("Используйте /start для начала работы с ботом.")
                    return
            return await handler(event, data)

        async with self.session_factory() as session:
            user = await user_repo.get_by_id(session, user_id)
            await session.commit()
        data["user"] = user
        data["user_id"] = user_id

        if user and user.status == "pending":
            if not _is_start_or_help(event):
                msg = _get_message_for_reply(event)
                if msg and hasattr(msg, "answer"):
                    await msg.answer(
                        "⏳ Ожидайте одобрения от администратора. Доступны только команды /start и /help."
                    )
                if isinstance(event, CallbackQuery):
                    if hasattr(event, "answer"):
                        await event.answer()
                return

        return await handler(event, data)
