"""Парсер MD-файла для импорта проектов и задач."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


def _parse_date(s: str) -> date | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%d.%m.%Y").date()
    except ValueError:
        return None


def _parse_quota(s: str) -> Decimal | None:
    s = (s or "").strip().replace(",", ".")
    if not s:
        return None
    try:
        v = Decimal(s)
        if v < 0:
            return None
        return v
    except (InvalidOperation, ValueError):
        return None


def parse_md_import(text: str) -> tuple[list[tuple[str, date | None, Decimal | None, list[tuple[str, date | None, Decimal | None]]]], list[str]]:
    """
    Парсит текст в формате шаблона импорта.
    Возвращает (данные, список ошибок).
    Данные: список кортежей (название_проекта, дедлайн_проекта|None, квота_проекта|None, список_задач).
    Каждая задача: (название, дедлайн|None, квота_часов|None).
    """
    errors: list[str] = []
    result: list[tuple[str, date | None, Decimal | None, list[tuple[str, date | None, Decimal | None]]]] = []
    current_project: tuple[str, date | None, Decimal | None, list[tuple[str, date | None, Decimal | None]]] | None = None

    for line_num, line in enumerate(text.splitlines(), 1):
        line = line.rstrip()
        stripped = line.strip()

        # Заголовок проекта: ## Проект: Name или ## Проект: Name | DD.MM.YYYY | quota
        if stripped.startswith("#") and "Проект:" in stripped:
            # Закрываем предыдущий проект
            if current_project:
                result.append(current_project)

            rest = stripped.lstrip("#").strip()
            if not rest.lower().startswith("проект:"):
                errors.append(f"Строка {line_num}: ожидается «Проект: Название»")
                current_project = None
                continue
            rest = rest[8:].strip()  # после "Проект:"
            parts = [p.strip() for p in rest.split("|")]
            name = parts[0].strip() if parts else ""
            if not name:
                errors.append(f"Строка {line_num}: не указано название проекта")
                current_project = None
                continue
            proj_deadline = _parse_date(parts[1]) if len(parts) > 1 and parts[1] else None
            proj_quota = _parse_quota(parts[2]) if len(parts) > 2 and parts[2] else None
            current_project = (name, proj_deadline, proj_quota, [])
            continue

        # Строка задачи: - Name | DD.MM.YYYY | quota
        if stripped.startswith("-") and current_project is not None:
            rest = stripped[1:].strip()
            parts = [p.strip() for p in rest.split("|")]
            task_name = (parts[0] if parts else "").strip()
            if not task_name:
                errors.append(f"Строка {line_num}: пустое название задачи")
                continue
            task_deadline = _parse_date(parts[1]) if len(parts) > 1 and parts[1] else None
            task_quota = _parse_quota(parts[2]) if len(parts) > 2 and parts[2] else None
            current_project[3].append((task_name, task_deadline, task_quota))
            continue

        # Пустая строка — игнорируем
        if not stripped:
            continue

        # Иначе — возможно, задача без текущего проекта
        if stripped.startswith("-"):
            errors.append(f"Строка {line_num}: задача указана до объявления проекта")

    if current_project:
        result.append(current_project)

    return result, errors
