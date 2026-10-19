# PostgreSQL: локальная серверная проверка

Дополнение для Linux, 18 октября 2026: [отдельный PostgreSQL 18.6 и runner Python](wb-postgres-follow-up.md) — 109 проверок без пропусков, финансовые сценарии/RACI и миграционный roundtrip. Описанный ниже portable PowerShell-контур относится к прежней проверке Windows.

Portable PostgreSQL запускается только для тестов на `127.0.0.1:55432`, без
системной установки и службы Windows. SQLite рабочей демонстрации не изменяется.
Каждый запуск получает отдельный каталог `.tools/postgresql/runs/<uuid>/data`,
сгенерированный тестовый пароль SCRAM и журналы. Данные сохраняются после остановки.
`.tools/` должен быть исключён из Git; `session.json` содержит только временный
тестовый пароль, его не следует публиковать.

## Источник binaries

[Официальная страница PostgreSQL Windows](https://www.postgresql.org/download/windows/)
указывает на [ZIP archives EDB](https://www.enterprisedb.com/download-postgresql-binaries).
На 5 октября 2026 проверен vendor-link для PostgreSQL 17.11 Windows x64:
`https://sbp.enterprisedb.com/getfile.jsp?fileid=1260616`, redirect:
`https://get.enterprisedb.com/postgresql/postgresql-17.11-5-windows-x64-binaries.zip`.
Размер: 381531864 байт. Локально вычисленный SHA256:
`80379b2c04d51c30225532e0ae04509899141e9957ed096fe749d7fd9df8f82f`.
Это отпечаток скачанного файла, а не опубликованная vendor-подпись.

Извлечены только `pgsql/bin`, `pgsql/lib`, `pgsql/share` и лицензии server/CLI в
`.tools/postgresql/pgsql`. pgAdmin и StackBuilder не запускаются. Версия подтверждена
`postgres.exe --version`: PostgreSQL 17.11. PostgreSQL License находится рядом с binaries.
Скрипт не скачивает зависимости и не принимает интерактивные лицензии.

## Повторить

Из корня workspace в PowerShell, с существующими `.venv` и portable binaries:

```powershell
./scripts/test_postgres_local.ps1
```

Команда создаёт cluster, проверяет свободный порт, запускает сервер скрыто,
выполняет `tests/test_postgres.py` и `scripts.check_postgres_roundtrip`, затем
останавливает только принадлежащий ей сервер через `pg_ctl -m fast` даже при
ошибке тестов. Проверка PID и полного пути postgres.exe предотвращает остановку
постороннего процесса. Для другого свободного loopback-порта: `-Port 55433`.

Для раздельной диагностики:

```powershell
./scripts/test_postgres_local.ps1 -Mode Start
./scripts/test_postgres_local.ps1 -Mode Test -SessionPath '<путь, выведенный Start>/session.json'
./scripts/test_postgres_local.ps1 -Mode Stop -SessionPath '<тот же путь>/session.json'
```

В Windows sandbox `initdb` может выдавать `could not create restricted token:
error code 87`. В этой сессии штатный runner разрешён автоматическим review вне
sandbox; это не требует службы или системного инсталлятора. При отказе политики
используйте PostgreSQL service существующего CI, не меняя sandbox обходными путями.
Проверка управления сервером основана на
[официальном pg_ctl](https://www.postgresql.org/docs/17/app-pg-ctl.html).

## Проверено 6 октября 2026, v0.24

На реальном PostgreSQL 17.11 четыре серверных теста прошли: миграции и Numeric money,
неизменяемый audit trigger, конкурентный scheduler, дедупликация/агрегация 50
конкурентных событий, конкурентный global/tenant scanner сроков документов
качества без повторной доставки. Отдельная свежая schema прошла `head → base → head` до
`dbe14c7c2a10`. Повторный portable Test: 4 passed за 6.48 секунды; проверены
worker с savepoints и миграции текущей схемы, включая retention/RFQ/quality
и составные индексы (tenant_id, created_at, id) для четырёх paged списков.
Отдельно synthetic direct SQL UPDATE и DELETE для `rfq_events` и
`quality_expiry_milestones` отклонены append-only triggers; обе исходные строки
сохранились. Это четыре фактические проверки PostgreSQL guards, без изменения
бизнес-данных: данные созданы только в свежей disposable schema. Тестовые schemas
удаляются в finally; owned сервер PID 13824 штатно остановлен.
После этого на отдельном owned cluster выполнена [проверка logical restore](postgres-restore-validation.md)
того же head; PID 23076 штатно остановлен. Свободный loopback-порт 55432 проверен.
Локальная проверка не подтверждает конфигурацию, резервирование, доступность или
эксплуатационную готовность будущего production сервера.
