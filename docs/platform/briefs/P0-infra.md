# P0. Инфраструктура ядра

Цель: у новой платформы есть отдельный вход для 9 человек, свой API-слой `/v3`, стенд на копии базы, внешние бэкапы и всё готовое для домена platform.slimteam.ru. Прод при этом не трогаем: юниты, Caddy и env ставит Claude или владелец по инструкции из этого пакета.

## 1. Каркас `/v3`
- `apps/api/domains/platform_v3/__init__.py` — общий `APIRouter(prefix='/v3')`, подключить в `apps/api/main.py` рядом с другими роутерами.
- `GET /v3/me`: кто вошёл, роли, разделы, доступные роли (из `security.py` `DOMAIN_ROLES`), настройки интерфейса пользователя (тема, плотность, закреплённые разделы).
  - Таблица `platform_user_prefs` (tenant_id, subject, prefs jsonb, updated_at). `PUT /v3/me/prefs`.
- `GET /v3/health`: версия, время последней синхронизации по площадкам (из `marketplace_sync_streams`), состояние ИИ-раннера (из `ai_jobs`).
- `GET /v3/events` — SSE-поток событий пользователя:
  - прогресс `ai_jobs`;
  - новые уведомления (`notifications`);
  - завершение синхронизаций.
  - Реализовать через опрос базы раз в 2–3 секунды внутри генератора, с heartbeat каждые 20 секунд. Отдельного брокера не вводить.
- Генерация клиента: скрипт `pnpm --filter api-types generate:platform` → `apps/platform/src/api/schema.d.ts`, только пути `/v3/*` и нужные auth-пути. OpenAPI берётся из `scripts/export_openapi.py`.

## 2. Личные входы
Сейчас `apps/api/domains/local_auth.py` умеет `/setup` (одноразовый токен) и `/login`.

Добавить в `/v3/admin/users` (только head и admin):
- список пользователей;
- создать пользователя: имя, логин, роли из head, marketplace_manager, designer, admin, viewer. В ответ выдаётся одноразовая ссылка-приглашение со сроком 72 ч; токен хранится хешем;
- сменить роли, заблокировать, сбросить пароль (новая ссылка).

Для пользователя:
- `POST /v3/auth/accept-invite` (токен + пароль);
- `POST /v3/auth/password` (смена пароля);
- ограничение попыток входа: 5 за 15 минут на логин и на IP, таблица попыток.

Всё пишется в `audit`. `cash_payroll_grants` не трогаем.

Демо-входы: при `PLATFORM_MODE=true` `/demo/*` отвечает 404, даже если `DEMO_MODE=true`.

## 3. Отдача платформы одним процессом
- `apps/api/platform_main.py`:
  - API (существующий `app`) монтируется под `/api`;
  - статика `apps/platform/dist` отдаётся с SPA-фолбэком на `index.html`;
  - `Cache-Control`: для `assets/*` — immutable, для `index.html` — no-cache;
  - безопасные заголовки: CSP, `X-Frame-Options`, `Referrer-Policy`.
- Cookie `slim_session` работает и на новом origin. `WEB_ORIGIN` уже принимает список через запятую — проверить, что login, logout и проверка Origin работают для двух origin одновременно. Добавить тест.
- `deploy/platform/`:
  - `slimteam-platform-api.service`: uvicorn `apps.api.platform_main:app` на 10.77.0.11:3010, env-файл `.env.platform`; в git кладётся шаблон `deploy/platform/platform.env.example`, без секретов;
  - `Caddyfile.platform` — блок `platform.slimteam.ru` по образцу `deploy/slimteam-demo/Caddyfile`, но без noindex-исключений и с `max_size 50MB` для фото;
  - `README.md`: установка по шагам, проверка, откат.

## 4. Стенд на копии базы
- `scripts/stand-refresh.sh`:
  - берёт свежий дамп из `artifacts/backups/` (делает `scripts/backup_postgres.py`);
  - восстанавливает в базу `slimteam_stand` на том же кластере PostgreSQL;
  - обезличивает: сбрасывает пароли `local_accounts` и сессии.
- Шаблон env стенда `deploy/platform/stand.env.example`, где `DATABASE_URL` указывает на `slimteam_stand`.
- Стенд-API платформы — порт 13110: тот же `platform_main`, база стенда, `PLATFORM_MODE=true`, `COOKIE_SECURE=false`.

## 5. Внешние бэкапы
- `scripts/backup_offsite.sh`: после ежедневного дампа копирует его через `ssh archive-10-10-1-88` (конфиг ssh уже есть) в `/mnt/archive/ubuntuai/slimteam-pg/`.
  - Хранение: 14 дневных и 8 недельных копий.
  - Проверка размера и `pg_restore --list` после копирования.
- Unit или timer: шаблон в `deploy/platform/`.

## Приёмка
- pytest на `/v3/me`, prefs, users/invite/accept/password, ограничение попыток, `PLATFORM_MODE` (демо 404), два origin.
- `alembic check` чистый, миграция проверена на `slimteam_stand`.
- `curl` к стенду :13110:
  - `/api/v3/health` → 200;
  - `/` отдаёт `index.html` (заглушку, если `dist` пуст);
  - SSE-поток держится 2 минуты с heartbeat.
- Отчёт `docs/platform/reports/P0.md`.
