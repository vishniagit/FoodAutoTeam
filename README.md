# SlimTeam

Рабочая платформа команды маркетплейсов. Интерфейс на React, TypeScript и Vite устанавливается как PWA и работает на [platform.slimteam.ru](https://platform.slimteam.ru).

- `apps/platform` — интерфейс, справка и проверки Playwright.
- `apps/api` — FastAPI, SQLAlchemy, PostgreSQL и миграции Alembic.
- `apps/worker` — загрузка данных, очереди и расчёты.
- `marketplace-sales` — Python-пакет и CLI учёта продаж.

Начните с [архитектуры](docs/platform/ARCHITECTURE.md), [инструкции пользователя](docs/platform/guide/GUIDE.md) или [эксплуатации](docs/platform/OPERATIONS.md). Исторические материалы собраны в [указателе документации](docs/README.md).

## Локальная проверка

Требуются Python 3.12+, Node.js 24+ и pnpm 11.25.0. Команды выполняются из корня репозитория.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r apps/api/requirements.txt -c apps/api/requirements.lock
.venv/bin/python -m pip install -r requirements-dev.txt
pnpm install --frozen-lockfile
scripts/full-check.sh --quick
```

`pnpm dev` запускает Vite на `127.0.0.1:13111`. Он направляет запросы API на локальный стенд на порту 13110. Для проверок с учебными данными используйте `apps/platform/e2e/doc-run.sh`. Скрипт запускает отдельный PostgreSQL с локальным сокетом, API и браузер.

`pnpm --dir apps/platform generate:api` обновляет снимок OpenAPI и типы клиента. Порядок полной проверки с временной базой описан в [инструкции эксплуатации](docs/platform/OPERATIONS.md#ночная-проверка).
