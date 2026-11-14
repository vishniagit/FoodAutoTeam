# PA2. API экранов: Финансы/P&L, Отзывы и вопросы, Закупки и склад, Настройки (бэкенд для P6, P11, P12)

Статус: бриф к выполнению (Claude, 14.11).
- **База:** ветка `platform/integration`.
- **Интерфейс не делается.** Здесь только витринные эндпоинты `/v3`.
- **Правила:** `docs/platform/briefs/README.md`.
- **Стенд:** тот же, что в `PA1-api-core.md`, раздел «Стенд»: адрес http://127.0.0.1:13110, входы, свой uvicorn на 13112–13119. **Не конфликтовать по портам с PA1:** PA1 берёт 13112–13115, PA2 — 13116–13119.
- **Прототипы:** P1 `~/Foodautoteam-wt/P1/apps/platform/src/lab/screens/*`.

## Сделать
1. **Финансы и P&L** (`platform_v3/finance.py`):
   - `GET /v3/pnl?months=2026-09,2026-10`:
     - строки (`pnl.report`): amount, draft_amount, status, issues, ручные правки, план и прогноз;
     - итоги с пометкой полноты;
     - данные для водопада;
     - отклонения месяц к месяцу.
   - `PUT /v3/pnl/{month}/manual/{code}`: ручная строка с версией и историей.
   - `GET /v3/pnl/{month}/close` и `POST`: чек-лист закрытия месяца (9 шагов) и статус.
   - Расходы и журнал:
     - `GET /v3/expenses?period=&category=&review=` (`cash_ledger`);
     - `PATCH /v3/expenses/{id}`: разнесение, категория, период; с версией;
     - правила `cash_rules`;
     - связанные источники Google Sheets (`finance_sources`): список, статус, история изменений источника.
   - `GET /v3/finance/structure` (`expense_structure`), `GET /v3/finance/unit` (`product_economics`), `GET /v3/finance/payouts`.
   - **Себестоимость:** `GET /v3/costs` — статус по SKU (подтверждена, нет, без даты) и привязанная ИИ-таблица (P8).
   - **Зарплатные строки — только при `cash_payroll_grants`.** Обход запрещён, тест обязателен.
2. **Отзывы и вопросы** (`platform_v3/feedback.py`):
   - `GET /v3/feedback`: единая лента WB, Ozon, ЯМ; фильтры (площадка, оценка, товар, без ответа, срок); курсор. Источники `reviews_v2`, `questions_v2`, `yandex_communication`.
   - `POST /v3/feedback/{id}/draft`: ИИ-черновик ответа. Новые задачи `review_reply` и `question_answer` в `ai_jobs`. Владелец 14.11 разрешил отправлять тексты покупателей в Codex — зафиксируй решение в `docs/permissions.md`. В тестах только мок Codex.
   - Шаблоны ответов: CRUD.
   - `POST /v3/feedback/send`: пакет подтверждённых ответов → черновики `mp_actions` вида `review_reply` / `question_answer` (P7).
   - `GET /v3/feedback/insights`: темы жалоб по товарам, динамика рейтинга.
3. **Закупки и склад** (`platform_v3/supply.py`): `GET /v3/supply/replenishment`, `GET /v3/supply/stock`, склад 1С, зависшие остатки, оборачиваемость, раскладка Ozon по регионам, заказы поставщикам, поставщики, лоты. Источники: `supply`, `planning`, `stock_v2`, `wb_stock_v2`, `turnover_v2`, `warehouse_stock`, `purchase_orders_v2`, `supplier_directory`, `lots_v2`.
4. **Настройки** (`platform_v3/settings.py`):
   - интеграции: состояние потоков и время синхронизации; токены только как «задан / не задан»;
   - уведомления и Telegram;
   - журнал действий (`audit_v2`), сессии;
   - ИИ-очередь и лимиты (`ai_gateway`);
   - флаги автоматизации: только чтение, кроме явно безопасных.
5. **Общее:** pydantic-схемы ответов, права, время ответа меньше 300 мс на стенде.

## Приёмка
- pytest на каждый эндпоинт: права, пустые данные, обычный случай. Отдельные тесты на зарплатный доступ.
- Сверка на стенде: P&L октября в `/v3/pnl` совпадает с `pnl.report`. `draft_amount` прибыли до налогов — 1 143 283,67 на состоянии стенда (если отличается, объяснить разницу в отчёте).
- Клиент перегенерирован.
- Отчёт `docs/platform/reports/PA2.md`. Коммиты не нужны.
