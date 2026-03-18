"""Генерация Excel-отчётов (openpyxl)"""
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

from db.models import Task, TimeSession
from services.stats import format_duration, format_money


def _header_fill():
    return PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")


def _summary_fill():
    return PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")


def _thin_border():
    return Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )


def build_report(
    user_name: str,
    rate_per_hour: Decimal,
    month: int,
    year: int,
    total_minutes: int,
    total_amount: Decimal,
    working_days: int,
    avg_min_per_day: float,
    by_projects: list[tuple[str, int, Decimal]],
    details: list[tuple[datetime, str, str, datetime | None, int, Decimal, str]],
    tasks_summary: list[tuple[str, str, str, float | None, float, str | None, str | None, str]],
) -> BytesIO:
    """Создаёт xlsx в памяти. Листы: Summary, Details, Tasks."""
    wb = Workbook()
    ws_summary = wb.active
    ws_summary.title = "Summary"

    # Лист 1: Сводка
    ws_summary.merge_cells("A1:D1")
    ws_summary["A1"] = f"Отчёт за {_month_name(month)} {year}"
    ws_summary["A1"].font = Font(bold=True, size=14)
    ws_summary["A2"] = "Сотрудник"
    ws_summary["B2"] = user_name
    ws_summary["A3"] = "Ставка"
    ws_summary["B3"] = f"{rate_per_hour:,.0f} ₽/ч".replace(",", " ")
    ws_summary["A5"] = "Итого часов"
    ws_summary["B5"] = round(total_minutes / 60, 2)
    ws_summary["A6"] = "Итого сумма"
    ws_summary["B6"] = f"{total_amount:,.0f} ₽".replace(",", " ")
    ws_summary["A7"] = "Рабочих дней"
    ws_summary["B7"] = working_days
    ws_summary["A8"] = "Среднее ч/день"
    ws_summary["B8"] = round(avg_min_per_day / 60, 2) if avg_min_per_day else 0
    ws_summary.column_dimensions["A"].width = 18

    row = 10
    ws_summary["A10"] = "Проект"
    ws_summary["B10"] = "Часы"
    ws_summary["C10"] = "Сумма"
    for c in ("A10", "B10", "C10"):
        cell = ws_summary[c]
        cell.fill = _header_fill()
        cell.font = Font(bold=True)
    row = 11
    for proj_name, mins, amount in by_projects:
        ws_summary[f"A{row}"] = proj_name
        ws_summary[f"B{row}"] = round(mins / 60, 2)
        ws_summary[f"C{row}"] = f"{amount:,.0f} ₽".replace(",", " ")
        row += 1

    # Лист 2: Детализация
    ws_details = wb.create_sheet("Details", 1)
    headers = ["Дата", "Проект", "Задача", "Начало", "Конец", "Длительность (ч)", "Сумма (₽)", "Тип"]
    for col, h in enumerate(headers, 1):
        cell = ws_details.cell(row=1, column=col, value=h)
        cell.font = Font(bold=True)
        cell.fill = _header_fill()
    for r_idx, row_data in enumerate(details, 2):
        started, proj, task, end_dt, dur_min, amount, typ = row_data
        ws_details.cell(row=r_idx, column=1, value=started.strftime("%d.%m.%Y"))
        ws_details.cell(row=r_idx, column=2, value=proj)
        ws_details.cell(row=r_idx, column=3, value=task)
        ws_details.cell(row=r_idx, column=4, value=started.strftime("%H:%M"))
        ws_details.cell(row=r_idx, column=5, value=end_dt.strftime("%H:%M") if end_dt else "")
        ws_details.cell(row=r_idx, column=6, value=round(dur_min / 60, 2))
        ws_details.cell(row=r_idx, column=7, value=f"{amount:,.0f}".replace(",", " "))
        ws_details.cell(row=r_idx, column=8, value=typ)
    for c in range(1, len(headers) + 1):
        ws_details.column_dimensions[get_column_letter(c)].width = 14
    ws_details.freeze_panes = "A2"

    # Лист 3: По задачам
    ws_tasks = wb.create_sheet("Tasks", 2)
    task_headers = ["Проект", "Задача", "Статус", "Квота (ч)", "Потрачено (ч)", "Дедлайн", "Выполнена", "Оценка"]
    for col, h in enumerate(task_headers, 1):
        cell = ws_tasks.cell(row=1, column=col, value=h)
        cell.font = Font(bold=True)
        cell.fill = _header_fill()
    for r_idx, row_data in enumerate(tasks_summary, 2):
        for c_idx, val in enumerate(row_data, 1):
            cell = ws_tasks.cell(row=r_idx, column=c_idx, value=val)
            if c_idx == 3:
                status = row_data[2] if len(row_data) > 2 else ""
                assessment = row_data[7] if len(row_data) > 7 else ""
                if status == "done":
                    cell.fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
                elif assessment == "задержка":
                    cell.fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    for c in range(1, len(task_headers) + 1):
        ws_tasks.column_dimensions[get_column_letter(c)].width = 14
    ws_tasks.freeze_panes = "A2"

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _month_name(month: int) -> str:
    names = {
        1: "Январь", 2: "Февраль", 3: "Март", 4: "Апрель", 5: "Май", 6: "Июнь",
        7: "Июль", 8: "Август", 9: "Сентябрь", 10: "Октябрь", 11: "Ноябрь", 12: "Декабрь",
    }
    return names.get(month, str(month))
