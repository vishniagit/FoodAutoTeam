# LEG — убрать старое приложение и его маршруты (30.11.2026)

**База:** ветка `platform/LEG` от `e2ed9e41` (прод, выпуск 58).

## Откуда пакет
Владелец 30.11: «Скачивается только с маркетплейсов и принимаем остатки. Больше ничего».
- Внешних клиентов у старых маршрутов нет. Наружу платформа только забирает данные площадок; снаружи приходит только приём остатков 1С.
- Плюс новые публичные вещи платформы, которые остаются: API магазина `/public/v1/*`, короткие ссылки `/go/*`, опубликованные картинки `/media/*`.

**Старое приложение `apps/web` (Next.js) не работает:**
- юниты `slimteam-local`, `slimteam-demo-web`, `slimteam-demo-api` выключены, порты 3000, 3001, 8765, 8766 не слушаются;
- `slimteam.planner-rm.ru` отвечает 302.

Инвентаризация — `docs/platform/ARCHITECTURE.md` § «Старое приложение» (пакет BLK): 58 роутеров и 19 сервисов только для старого приложения, около 8,3 тыс. строк; `apps/web` — около 159 тыс. строк.

**Вызовы на проде за 14 дней вне `/v3`** (журнал `slimteam-platform-api`, Claude) — **всё это должно продолжать работать:**
```
GET /notifications/inbox/summary, GET /notifications/inbox, POST /notifications/inbox/read
GET /health
POST /auth/local/login
GET /assistant/answers/{call_id}, /assistant/status, /assistant/conversations, /assistant/conversations/{conversation_id}, POST /assistant/ask
PATCH /v2/products/{sku_id}/data, PUT /v2/products/{sku_id}/bundle, GET /v2/products/attention
GET /notification-settings/digest
GET /samples
GET /v2/sales/overview, GET /v2/sales/month, GET /v2/settings/overview, GET /v2/automation/rules
POST /integrations/onec/stock
POST /catalog/{sku_id}/archive
```
Учесть и всё, что вызывает `apps/platform` (статически, через `apiFetch` и сгенерированный клиент), воркеры и скрипты.

## Задача
1. **Убрать монтирование и код старых маршрутов,** которые не нужны:
   - не вызываются из `apps/platform`;
   - не входят в список выше;
   - не нужны воркерам, `/public`, `/go`, `/media`, приёму 1С и Telegram-боту.

   Каждый удалённый роутер — с проверкой, что его модель, таблица или функция не используются живым кодом. Сервисы, которые станут недостижимыми, — удалить.
   - Тесты, которые проверяют только удалённое, — удалить.
   - Тесты общих частей — оставить или перенести.
2. **Удалить `apps/web` целиком и всё, что живёт только ради него:**
   - workspace в `pnpm-workspace.yaml` и корневом `package.json`;
   - `pnpm-lock.yaml` обновить офлайн; `pnpm install --offline --frozen-lockfile` после изменения должен работать;
   - скрипты `scripts/*` для старого веба (`dev.mjs`, превью, `full-check.sh` с `apps/web` — переписать на `apps/platform` или удалить);
   - `deploy/slimteam-demo/`;
   - `tools/lint`, `tools/ui-check/run.sh` — части только для старого веба;
   - генерация типов старого клиента.
3. **Таблицы базы не трогать:** ни миграций с удалением, ни очистки данных. Модели таблиц, которые остаются в базе, оставить в `Base.metadata`, чтобы `alembic check` не предлагал их удалить. Таблицы, оставшиеся только ради старых данных, перечислить в отчёте.
4. **Обновить:**
   - `tools/blocks/blocks.json` и `baseline.json` — блок `legacy` должен опустеть или почти опустеть;
   - `docs/platform/ARCHITECTURE.md`, `docs/README.md`, `CLAUDE.md` в корне — сейчас описывает Next.js и `apps/web` как текущий интерфейс; переписать под новую платформу кратко и точно;
   - `docs/platform/OPERATIONS.md`, если затронуто.
5. **OpenAPI:** изменения только в удалённых маршрутах. Перечень удалённых путей — в отчёт.

## Запреты
- Как в `docs/platform/briefs/README.md`: без сети, без `.env*`, без коммитов, без перезапуска и удаления юнитов на сервере, боевую базу не трогать.
- Не менять поведение оставшихся маршрутов и экранов.

## Проверка
- полный pytest — раннер ночной проверки (`scripts/platform_nightly.py`, `pytest_databases` + `pytest_shards`);
- vitest, typecheck, lint, build, `help:coverage`, `alembic check` на временном PostgreSQL;
- `scripts/ui-census.cjs` на учебном стенде (`apps/platform/e2e/doc-run.sh census`): сборка до и после — 0 тревог;
- `tests/test_blocks.py`;
- в отчёте `docs/platform/reports/LEG.md`: сколько строк и файлов удалено, список удалённых маршрутов, оставшиеся таблицы старых данных, что проверено.

**Память — жёстко:** на сервере прод. Не больше двух процессов pytest. Перед браузером и полным прогоном `free -g`. С 02:15 до 02:30 UTC — бэкап.
