# Контракт платформы

`schema.d.ts` генерируется из работающей модели OpenAPI FastAPI без запуска
сервера и без подключения к базе:

```bash
pnpm --filter api-types generate:platform
```

Нужны `.venv/bin/python` (или `PYTHON`) и зависимости `tools/api-types`.
Экспортёр `scripts/export_openapi.py --platform` оставляет `/v3/*`, личный вход,
logout и OIDC-пути, затем только используемые схемы. Демонстрационный вход и
legacy API в контракт не входят. Файл не редактировать вручную.

URL для клиента `openapi-fetch` — `/api`, cookie отправляется в том же origin.
У `/v3/health` тоже требуется личный вход. Для изменяющих запросов браузер
передаёт Origin, он должен входить в WEB_ORIGIN. SSE `/api/v3/events` открывается
через EventSource с cookie. После `ready` запрашивать актуальные экраны; после
`auth_required` закрывать поток и возвращать пользователя на вход.
