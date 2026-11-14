# P7. Действия в кабинетах WB, Ozon и Яндекс Маркета (бэкенд)

Статус: бриф к выполнению (уточнён Claude 14.11).
- **База:** ветка `platform/P0`: `/v3`, SSE и личные входы уже там.
- **Интерфейс:** не делается. Экраны появятся в P10 и P11; здесь только API, сервисы, воркер и тесты.
- **Правила:** `docs/platform/briefs/README.md`.

## Главный запрет
**Не делать ни одного сетевого запроса к API WB, Ozon и ЯМ.** Ни чтение, ни запись, ни «проверочный» вызов.
- Форматы запросов и ответов брать из официальной документации, через веб-поиск и чтение страниц:
  - dev.wildberries.ru (openapi.wildberries.ru);
  - docs.ozon.ru/api/seller;
  - yandex.ru/dev/market/partner-api.
- Каждый эндпоинт в коде сопровождать ссылкой на раздел документации в комментарии.
- Тесты гоняются на моках транспорта: `MarketplaceExecutor(transport=...)`.
- Живую запись включает Claude вместе с владельцем на тестовом SKU после приёмки.

## Что есть сейчас (переиспользовать)
- `apps/api/connectors/autopilot.py` — `MarketplaceExecutor`: `request(write=True)`, `preflight` (прочитать текущее), `submit`, сверка, `ExecutionError(uncertain)`, включение через `enabled(provider, kind, tenant)` и `AUTOPILOT_LIVE_WRITES`/`AUTOPILOT_LIVE_KINDS`. Уже умеет: цену WB и Ozon, ответ на отзыв WB и Ozon, паузу рекламы, название и описание WB.
- `apps/api/connectors/http.py` — `SafeHTTPClient`: retry, 429, Retry-After, лимиты WB.
- `apps/api/connectors/marketplace_work.py` — `CONTRACTS`, `request_interval`.
- Токены и аккаунты: `marketplace_accounts`, `.env.marketplaces`. Значения не читать и не печатать, работать через существующие загрузчики.

## Сделать
1. **Модель и миграция `mp_actions`** (после `z2d6f8b0c4e5`).
   - Поля: id, tenant_id, provider (wb, ozon, ym), kind, subject (sku/offer/review/question/promo), payload jsonb, preview jsonb (было → станет по полям), request jsonb (что уйдёт на площадку, без секретов), status (draft → confirmed → running → done | failed | verify_failed | cancelled), response jsonb, error, batch_id, created_by, confirmed_by, timestamps, version.
   - Индексы по tenant/status/subject.
2. **Виды действий первой волны.** Каждый вид — класс с методами `validate(payload)`, `read_current()`, `build_request()`, `verify(after)`.

   | kind | WB | Ozon | ЯМ |
   |---|---|---|---|
   | `card_create` | content/v2/cards/upload | v3/product/import + v1/product/import/info | offer-mappings/update |
   | `card_update` | content/v2/cards/update | v3/product/import (обновление) | offer-mappings/update |
   | `card_media` | content/v3/media/save (по URL) | v1/product/pictures/import | в составе offer-mappings |
   | `price` | api/v2/upload/task | v1/product/import/prices | offer-prices/updates |
   | `promo_join` / `promo_leave` | календарь акций (по документации) | v1/actions/products/activate, deactivate | promos/offers/update |
   | `review_reply` | feedbacks/answer | v1/review/comment/create | goods-feedback/comments/update |
   | `question_answer` | questions (ответ) | v1/question/answer/create | ответы на вопросы (по документации) |

   - Точные пути и версии сверить с документацией: часть путей в таблице приблизительная.
   - Асинхронные операции (карточки WB и Ozon возвращают задачу или статус импорта) переходят в `running`. Воркер дочитывает статус, затем `done` или `failed` с текстом ошибки площадки на русском.
3. **Сухой прогон по умолчанию.** Если вид не включён в `AUTOPILOT_LIVE_KINDS` или нет `AUTOPILOT_LIVE_WRITES=true`, действие строит запрос, сохраняет его в `request` и переходит в статус `dry_run_ok` без сетевого вызова. Добавить этот статус.
4. **Справочники категорий** (`mp_categories`, `mp_attributes`, `mp_attribute_values`).
   - Модели, миграция, сервис `services/mp_catalog.py`, задача воркера раз в сутки (по умолчанию выключена флагом, включает Claude).
   - Чтение с соблюдением `request_interval`; значения словарей подгружаются лениво по категории.
   - Функции `required_attributes(provider, category)` и `validate_card(provider, category, card)` нужны P10.
5. **API `/v3/actions`** (`domains/platform_v3/actions.py`):
   - `POST /v3/actions`: черновик, один или пакет; в ответе preview и ошибки валидации.
   - `GET /v3/actions`: фильтры status/provider/kind/subject, курсорная пагинация.
   - `GET /v3/actions/{id}`.
   - `POST /v3/actions/{id}/confirm`, `/cancel`.
   - `POST /v3/actions/batches/{batch_id}/confirm`.
   - **Права:**
     - создавать: head, marketplace_manager; designer — только `card_*`;
     - подтверждать: head, marketplace_manager;
     - подтверждать собственный черновик можно (команда маленькая), но в audit пишется, кто создал и кто подтвердил.
   - Повтор после failed — только новым действием (copy), автоповторов записи нет.
6. **Исполнитель в воркере.**
   - Очередь из `mp_actions` в статусе `confirmed`, по одному на провайдера одновременно, с лимитами.
   - Перед записью `read_current()`. Если значение изменилось относительно preview — `failed` с причиной «на площадке уже другое значение».
   - После записи `verify`.
   - SSE-событие `mp_action` в `domains/platform_v3/events.py`.
7. **Журнал.** Каждое изменение статуса пишется в `audit` в той же транзакции.

## Приёмка
- pytest на каждый вид × площадку (моки): успех, ошибка валидации площадки, 429 с Retry-After, «значение изменилось», асинхронный статус (WB и Ozon), сухой прогон.
- pytest на права и на пакетное подтверждение.
- Тест-страж: ни один тест не открывает сокет к доменам wildberries.ru, ozon.ru, yandex.ru (подменённый транспорт падает при попытке).
- `alembic check` чистый. Миграция проверена на копии базы, как в P0 (свой PostgreSQL с дампом).
- Отчёт `docs/platform/reports/P7.md`: таблица видов × площадок со ссылками на документацию; что сделано; что осталось под вопросом в документации.
- Коммиты не нужны: метаданные worktree только для чтения, коммитит Claude.
