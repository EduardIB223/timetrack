"""Filters: IsAdmin, IsSuperAdmin, IsActive, LdCommand"""
import unicodedata
from aiogram.filters import BaseFilter
from aiogram.types import Message

from db.models import User


class IsAdmin(BaseFilter):
    """User has role admin or superadmin"""

    async def __call__(self, event, user: User | None = None, **kwargs) -> bool:
        if not user:
            return False
        return user.role in ("admin", "superadmin")


class IsSuperAdmin(BaseFilter):
    """User is superadmin"""

    async def __call__(self, event, user: User | None = None, **kwargs) -> bool:
        if not user:
            return False
        return user.role == "superadmin"


class IsActive(BaseFilter):
    """User status is active (can use bot fully)"""

    async def __call__(self, event, user: User | None = None, **kwargs) -> bool:
        if not user:
            return False
        return user.status == "active"


class IsPending(BaseFilter):
    """User is pending approval"""

    async def __call__(self, event, user: User | None = None, **kwargs) -> bool:
        if not user:
            return False
        return user.status == "pending"


def _normalize_ld(text: str) -> str:
    """Оставить только буквы, латинские l/d привести к л/д, нижний регистр."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    letters = []
    for c in t:
        cat = unicodedata.category(c)
        if cat not in ("Ll", "Lu", "Lt"):
            continue
        low = c.lower()
        if low in ("l", "л"):
            letters.append("л")
        elif low in ("d", "д"):
            letters.append("д")
        else:
            letters.append(low)
    return "".join(letters)


class LdCommand(BaseFilter):
    """Текст — команда остановки таймера: лд, ld, lda или смешанная раскладка."""

    async def __call__(self, event: Message) -> bool:
        if not event.text:
            return False
        t = _normalize_ld(event.text)
        # После нормализации: "лд", "ld", "lda" -> "лд" или "лда"
        if t in ("лд", "лда"):
            return True
        if len(t) == 2 and t.replace("l", "л").replace("d", "д") == "лд":
            return True
        return False
