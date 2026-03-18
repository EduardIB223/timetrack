# TimeTrack Bot

Telegram-бот для учёта рабочего времени и задач по ТЗ (см. `timetrack-bot-tz.html`).

## Стек

- Python 3.11+
- aiogram 3.x, БД: PostgreSQL (asyncpg) или SQLite (aiosqlite), FSM: Redis или память (MemoryStorage), openpyxl, APScheduler (заглушка)

## Быстрый старт

1. Скопировать `.env.example` в `.env` и заполнить:
   - `BOT_TOKEN` — токен от @BotFather
   - `SUPERADMIN_TG_ID` — ваш Telegram user_id (число). По умолчанию суперадмин один; дополнительных можно добавить через Панель администратора → Управление админами → Назначить суперадмина.
   - `DATABASE_URL`, `REDIS_URL` при необходимости (см. ниже)

2. **Локальный запуск без Docker** (рекомендуется для разработки):

```bash
pip install -r requirements.txt
```

В `.env` укажите:
- `DATABASE_URL=sqlite+aiosqlite:///timetrack.db` — база в файле `timetrack.db` в текущей директории
- `REDIS_URL=` (пусто) — FSM в памяти (состояние сбрасывается при перезапуске бота)

Запуск:

```bash
python main.py
```

3. Запуск через Docker (PostgreSQL и Redis в контейнерах):

```bash
docker-compose up -d
```

В `.env` для Docker укажите `DATABASE_URL=postgresql+asyncpg://...` и `REDIS_URL=redis://redis:6379/0`.

По умолчанию бот работает в режиме **polling**. Для webhook задайте `WEBHOOK_URL` в `.env`.

## Основные сценарии

- **Регистрация**: /start → ввод имени → email → подтверждение → ожидание одобрения админом.
- **Трекинг**: «▶️ Начать работу» → выбор проекта и задачи → таймер; команда **лд** останавливает сессию.
- **Проекты и задачи**: «📁 Мои проекты» — CRUD проектов и задач, квоты, дедлайны.
- **Статистика и Excel**: «📊 Моя статистика», «📥 Excel-отчёт».
- **Админ**: «🛡️ Панель администратора» — одобрение заявок, ставки, блокировка; суперадмин может назначать админов и суперадминов. «📄 Импорт из MD» — загрузка .md файла с проектами и задачами (формат в `docs/import_template.md`), выбор пользователя и массовое создание.

## Структура

- `bot/` — handlers, keyboards, states, filters, middlewares
- `db/` — модели, session, repositories
- `services/` — tracking, stats, excel, notifications
- `config/` — Pydantic settings
- `scheduler/` — заглушка APScheduler (итог месяца, напоминания)
- `alembic/` — миграции БД

Миграции: `alembic upgrade head` (после настройки `.env`).
