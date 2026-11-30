# SlimTeam

Рабочий интерфейс находится в `apps/platform`. Это PWA на Vite, React и TypeScript. FastAPI из `apps/api/platform_main.py` обслуживает сборку, API платформы под `/api`, публичный магазин `/public/v1`, ссылки `/go` и опубликованные файлы `/media`. Данные в PostgreSQL обрабатывают FastAPI и воркеры из `apps/worker`. [Карта архитектуры](docs/platform/ARCHITECTURE.md)

## Проверки

- `pnpm typecheck`, `pnpm lint`, `pnpm test:web`, `pnpm build`.
- `pnpm --dir apps/platform help:coverage --strict`.
- `scripts/run-pytest.sh` или pytest со своим `--basetemp`. Полный ночной прогон использует две независимые временные базы.
- `python -m alembic check` после миграции временной базы.
- `pnpm --dir apps/platform generate:api` обновляет OpenAPI и TypeScript.

Порядок выпуска и стендовой проверки описан в [эксплуатации](docs/platform/OPERATIONS.md). Ограничения пакетов и проверок указаны в [правилах исполнителя](docs/platform/briefs/README.md).

## Правила ядра

- Используйте `apps/api/connectors` для внешних транспортов. Запись на маркетплейсы идёт через очередь действий с предпросмотром, подтверждением и аудитом.
- Запрашивайте объект вместе с `tenant_id` и проверяйте права на API. Финансовые поля требуют отдельной проверки допуска.
- Деньги хранятся как Decimal/numeric, время в базе — UTC, календарные даты — date.
- Пишите аудит в транзакции действия и проверяйте версию при изменении объекта. Журнал аудита доступен только на добавление.
- Каждая применённая миграция остаётся неизменной. Сохраняйте данные и проверяйте upgrade и downgrade на копии.
- Секреты поступают из серверного окружения. Кабинет в базе хранит `secret_ref`.
