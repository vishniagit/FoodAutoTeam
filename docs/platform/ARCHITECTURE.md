# Блоки платформы SlimTeam

Платформа состоит из SPA `apps/platform`, FastAPI и воркеров. Браузер вызывает типизированный клиент из `apps/platform/src/api`. `apps/api/platform_main.py` раздаёт SPA, монтирует `apps/api/main.py` под `/api` и регистрирует публичные маршруты отдельно. В таблицах ниже пути `/v3` указаны относительно `/api`. Воркеры используют сервисы ядра и общую схему PostgreSQL. Этапы цикла перечислены в [apps/worker/cycle.py](../../apps/worker/cycle.py).

Владельцы файлов и публичные точки импорта перечислены в [blocks.json](../../tools/blocks/blocks.json). Код раздела может находиться в нескольких каталогах. Например, схема таблицы принадлежит тому же блоку, что её сервис, а редактор настроек 1С принадлежит складу. `shared` содержит общие модели, клиент API, UI и вспомогательные модули. `legacy` содержит прототипы `/lab`. Совместимые маршруты относятся к рабочим блокам, которые их обслуживают. Миграции закреплены за ядром. Доступность экранов и вторичные вкладки определяются [section-routing.ts](../../apps/platform/src/experience/section-routing.ts) и правами, полученными от API.

Названия ключей приведены по [реестру calc_settings](../../apps/api/services/calc_settings.py). Настройки хранятся в `platform_calc_settings`, читаются через `calc_settings.get` и видны в разделе «Настройки → Параметры». Права из [security.py](../../apps/api/security.py) дополняются проверками объекта, склада, кабинета, сотрудника или зарплатного доступа внутри сервисов. Примеры перевода ролей в разрешения также есть в [role_policies.py](../../apps/api/services/role_policies.py).

## 1. Работа (`work`)

- **Назначение и экраны.** «Мой день» собирает сводку и личную очередь. «Задачи» поддерживают список, канбан, календарь и карточку. В «Команде» находятся люди, нагрузка, процессы, база знаний и чаты. Правила задач и автоматизации доступны из «Автопилота».
- **API и код.** `/v3/myday`, `/v3/tasks`, `/v3/team`, `/v3/task-types`, `/v3/automations`. Роутеры `myday.py`, `tasks.py`, `task_tools.py`, `tasks_approvals.py`, `team.py`. Сервисы `platform_myday`, `platform_tasks`, `task_visibility`, `platform_team`, `group_chats`, `process_uat`. Интерфейс в `sections/{day,tasks,team,automation}`.
- **Хранение и фон.** `tasks`, `employees`, `task_transition_facts`, `workspace_task_schedules`, `workspace_processes`, `workspace_process_runs`, `group_chat_*`, `approval_*`, `automations`, `automation_runs`. Этапы `scheduler`, `delivery`, `scan`, `workspace_signals`, `automatic_capture`, `automations`. Уведомления доставляет ядро.
- **Параметры и права.** `tasks.*`, `myday.*`. `tasks.read/write` и ограничения видимости задачи, `team.read/write`, `automation.write`, `approvals.create/decide`. Календарь и профили ролей проверяются отдельно.
- **Связи.** `today_metrics` берёт готовность данных из `marketplace_work.coverage`. `platform_myday` компонует финансовые и операционные витрины. `task_visibility.query_visible_tasks` используют карточки товаров и прочие связанные объекты. `operations.emit` и `audit.log` связывают работу с ядром.
- **Проверка.** `test_platform_tasks*`, `test_task_transitions.py`, `test_group_chats*`, Vitest в `sections/tasks` и `sections/day`. После правки проверить три вида задач, открытие инспектора, создание и переход статуса с двумя ролями на учебных данных.

## 2. Товары (`products`)

- **Назначение и экраны.** Реестр и плитки, аудит карточки, сопоставление, матрица, документы и импорт. Карточка SKU объединяет данные, каналы, продажи, склад, задачи, документы, контент и отзывы.
- **API и код.** `/v3/products` и подмаршруты реестра, SKU, матрицы и аудита. `domains/platform_v3/{products,catalog,catalog_matrix}.py`, `services/{platform_products,platform_product_sections,catalog_matrix,card_audit,offer_units}.py`, `domains/workspace_v2_{catalog_edit,product_views}.py`. Интерфейс в `sections/products`.
- **Хранение и фон.** `skus`, `product_links`, `bundle_components`, `sku_code_aliases`, `sku_attributes`, `catalog_matrix_previews`, `catalog_matrix_batches`, `catalog_quality_snapshots`, `quality_documents`. Снимки и входные факты приходят из `platform_snapshots` и загрузок площадок.
- **Параметры и права.** `products.*`, `catalog.*`, `card_audit.*`, `new_product.*`. `catalog.read/write`, `compliance.read`, `content.read`. Себестоимость и финансовые поля требуют финансового доступа.
- **Связи.** `workspace_v2.metrics` и `card_audit_sources` агрегируют факты площадок. Карточка подключает `money_v2`, `replenishment`, `buyer_conversations` через серверные секции. Изменение каталога в матрице использует `update_product_data` и `update_product_bundle`.
- **Проверка.** `test_platform_products_p4.py`, `test_catalog_matrix*`, `test_card_audit*`, Vitest реестра и матрицы. Проверить переход из реестра в SKU и обратно с сохранёнными фильтрами, предпросмотр импорта и права на стоимость.

## 3. Продажи и аналитика (`sales`)

- **Назначение и экраны.** Продажи по площадкам, тренды, ABC, эластичность, география, воронка, цены, реклама, сигналы. «Что изменилось» содержит изменения, анализ, аномалии и SEO. «Отчёты» содержат сохранённые отчёты, конструктор, дашборды и витрину площадок.
- **API и код.** `/v3/sales`, `/v3/insights`, `/v3/reports`, `/v3/dashboards`, `/v3/charts`. Роутеры `sales.py`, `sales_reports.py`, `ads_search.py`, `marketplace_analytics.py`, `insights.py`, `reports.py`. Сервисы `platform_sales*`, `reports_v3*`, `sales_decision_metrics`, `marketplace_analytics`, `ads_search`. Интерфейс в `sections/{sales,ads-search,insights,reports}`.
- **Хранение и фон.** `fact_sku_day`, `saved_reports_v3`, `dashboards_v3`, `report_schedules_v3`, `report_deliveries_v3`, `marketplace_analytics_snapshots`, `marketplace_ad_clusters`, `marketplace_search_queries`, `sales_signal_*`. Этапы `marketplace_analytics`, `sales_signals`, `anomalies`, `report_schedules`, `telegram_reports` и `telegram_menu`. Факты публикует `facts_v3`.
- **Параметры и права.** `abc.*`, `trends.*`, `insights.*`, `channels.*`, `ads.waste_days`, `sync.settle_days`. `sales.read`, `reports.read`, `marketplace_reports.read`. Дополнительная проверка финансового доступа применяется к отчётам с финансовыми метриками. Запись цен идёт через «Автопилот».
- **Связи.** `reports_v3` читает семантические факты площадок и пользовательские `ai_tables`. `sales_coverage` использует `marketplace_work.coverage`. Финансовые показатели выводятся через `money_v2`. Расшифровки метрик маршрутизирует `/v3/explain`.
- **Проверка.** `test_reports_v3.py`, `test_insights_v3.py`, `test_marketplace_analytics*`, Vitest отчётов и продаж. Сравнить итог сводной с тем же периодом и набором SKU в финансах и проверить неполный период и раскрытие графика.

## 4. Финансы (`finance`)

- **Назначение и экраны.** P&L, закрытие и валидация месяца, расходы и ДДС, календарь, структура, юнит-экономика, выплаты и сверка, себестоимость, заявки, расчёты, бюджет, поставщики и партии.
- **API и код.** `/v3/pnl`, `/v3/finance`, `/v3/expenses`, `/v3/costs`. Роутеры `finance.py`, `finance_advanced.py`, `finance_input.py`, `expenses.py`. Сервисы `money_v2`, `pnl`, `pnl_sources`, `business_accrual`, `cash_ledger`, `expense_structure`, `payout_reconciliation`, `product_economics`. Интерфейс в `sections/finance`.
- **Хранение и фон.** `pnl_months`, `pnl_manual_lines`, `pnl_revisions`, `pnl_validation_runs`, `cash_entries`, `cash_accounts`, `cash_payroll_grants`, `expense_requests`, `finance_linked_sources`, `finance_source_runs`, `product_cost_versions`, `expected_payouts`, `bank_receipts`. Этапы `recurring`, `financial_validation`, `platform_snapshots` и отдельный `finance_sources_main.py`.
- **Параметры и права.** `unit.*`, `sync.sheets_stale_hours`, `sync.settle_days`. `finance.read`, права команд финансов, отдельные `cash_payroll_grants`, проверка закрытого периода и версии при записи.
- **Связи.** `pnl_sources` читает `ai_table_costs` и факты площадок через `money_v2`. `lot_costs` и `order_payments` опираются на партии и заказы закупок. `marketing_expenses` связывает расходы с размещением. Часть совместимых маршрутов находится в `domains/workspace_finance.py`.
- **Проверка.** `test_pnl*`, `test_money_v2.py`, `test_expense_requests*`, `test_finance_linked_sources*`, Vitest в `sections/finance`. Сверить начисления и ДДС по одинаковому периоду, проверить пустой источник, закрытие и ограничения на зарплатные данные.

## 5. Закупки и склад (`supply`)

- **Назначение и экраны.** Пополнение, остатки, склад 1С, фулфилмент, регионы и склады площадок, зависшие остатки, оборачиваемость. В закупках есть заказы, поставщики, партии, отгрузки, условия, параметры, риски, карантин и проблемы.
- **API и код.** `/v3/supply`, `/v3/supply/procurement`, настройки 1С под `/v3/settings`. Роутеры `supply.py`, `procurement.py`, `procurement_ops.py`, `fulfillment.py`, `onec.py`. Сервисы `replenishment`, `procurement_reads`, `shipment_plans`, `receipt_evidence`, `onec_stock`. Экраны в `sections/supply` и `sections/settings/Onec*`.
- **Хранение и фон.** `suppliers`, `purchase_orders`, `receipts`, `supplier_sku_conditions`, `sku_procurement_parameters`, `shipment_plans`, `receipt_evidence`, `warehouse_stock_snapshots`, `warehouse_stock_rows`, `fulfillment_decisions`, `onec_stock_attempts`. Этап `onec_freshness` и использование готовых загрузок площадок при расчёте пополнения.
- **Параметры и права.** `supply.*`, `stock.*`, `documents.*`, `sync.onec_stale_hours`. `procurement.read/write`, `procurement.order.write`, `suppliers.read/write`, `integrations.read/write` и границы SKU и склада.
- **Связи.** `replenishment` использует остатки и покрытие продаж вместе с условиями поставщика. `workspace_v2_buying.supply_line` также используется карточкой SKU и объяснениями. `receipt_evidence` передаёт факты финансам для привязки стоимости партии.
- **Проверка.** `test_supply_usability.py`, `test_procurement*`, `test_shipment_plans*`, `test_onec_stock*`, Vitest закупок и 1С. Проверить остатки и сроки поставки с полной и неполной загрузкой и безопасный предпросмотр заказа.

## 6. Отзывы и вопросы (`feedback`)

- **Назначение и экраны.** Лента отзывов и вопросов трёх площадок, аналитика причин, шаблоны и черновики ответов. Отправка проходит через предпросмотр и подтверждение.
- **API и код.** `/v3/feedback`, `domains/platform_v3/feedback.py`, `services/{platform_feedback,buyer_conversations,review_analysis,review_replies_v2}.py`. Интерфейс в `sections/feedback`.
- **Хранение и фон.** `reviews`, `workspace_reply_templates`, `buyer_threads`, `buyer_messages`, `buyer_thread_events`. Потоки `reviews` и `questions` читаются на этапе `marketplace`. Черновики обрабатывает ИИ-воркер, отправку обслуживает `mp_actions`.
- **Параметры и права.** `feedback.*`. Чтение по `reviews.read`, редактирование по `reviews.write`. Подтверждение дополнительно проверяется конвейером действий.
- **Связи.** `marketplace_capture.capture_reviews/capture_questions` загружают данные. `platform_feedback` подготавливает действие для `mp_actions` и обращается к `ai_jobs` для черновика.
- **Проверка.** `test_platform_feedback*`, `test_buyer_conversations*`, `test_review_analysis*`, Vitest ленты. Проверить фильтры, пустую ленту, сохранение шаблона и сухой прогон ответа.

## 7. Автопилот и действия (`autopilot`)

- **Назначение и экраны.** Правила, очередь подтверждения, журнал, размещённые в разделе правила задач и автоматизации. Карточки, цены, акции, ставки и ответы переходят от черновика к исполнению только через существующие проверки.
- **API и код.** `/v3/autopilot`, `/v3/actions`, `/v3/price-economics`, настройки цен под `/v3/sales`. `services/{platform_autopilot,autopilot_worker,mp_actions,mp_action_worker,mp_action_safety,price_economics}.py`, `connectors/{autopilot,mp_actions}.py`. Интерфейс в `sections/autopilot` и ценовых вкладках `sections/sales`.
- **Хранение и фон.** `autopilot_policies`, `autopilot_controls`, `autopilot_actions`, `autopilot_evidence`, `autopilot_economics`, `mp_actions`, `mp_action_lanes`, `mp_categories`, `mp_attributes`. Этапы `autopilot_deferral`, `autopilot`, `mp_actions`, `mp_catalog`.
- **Параметры и права.** `prices.*`, `ads.*`. Доступ к очереди по `autopilot.read`, к настройке правил по `automation.write`, плюс проверки вида операции, прав подтверждения и идентичности кабинета. Живые виды определяются эксплуатационной конфигурацией отдельно от `calc_settings`.
- **Связи.** `autopilot_planning` читает готовность из блока площадок, нормы и экономику из `price_economics` и финансов. `mp_actions` обслуживает команды контента и обратной связи. `mp_action_worker` выполняет проверку результата через адаптер площадки.
- **Проверка.** `tests/mp_actions`, `test_platform_autopilot*`, `test_autopilot*`, Vitest правил и очереди. Использовать записанные ответы, проверить предпросмотр, запрет без прав, повтор и журнал в сухом прогоне.

## 8. Контент и ИИ (`content`)

- **Назначение и экраны.** Мастер и очередь фабрики карточек, редактор фото и инфографики, режим упаковки, таблицы «Все», «Мои», «Общие», «Системные», карточка таблицы, ИИ-помощник и настройки маршрутов ИИ.
- **API и код.** `/v3/factory`, `/v3/design`, `/v3/editor`, `/v3/tables`, `/v3/ai`, `/assistant/*`. Сервисы `platform_factory`, `platform_editor`, `ai_tables`, `ai_table_ai`, `ai_jobs`, `ai_gateway` и `assistant`. Интерфейс в `sections/{factory,editor,tables,ai,ai-data}` и `shell/Assistant.tsx`.
- **Хранение и фон.** `design_projects`, `design_assets`, `design_project_revisions`, `content_cards`, `ai_tables`, `ai_table_columns`, `ai_table_rows`, `ai_table_views`, `ai_cell_runs`, `ai_jobs`, `ai_routes`, `ai_budgets`, `assistant_conversations`. `apps/worker/ai_jobs.py` обслуживает очередь. Системные источники таблиц используют готовые витрины.
- **Параметры и права.** Бюджеты, модели и таймауты ИИ хранятся в настройках маршрутов, отдельно от `calc_settings`. В расчётах системных таблиц применяются параметры источника. Фабрика проверяет `content.read/write`, редактор — разрешения дизайна, таблицы — разрешения раздела и ACL, ИИ-администрирование — отдельный доступ.
- **Связи.** `ai_table_sources` использует продажи, склад, отзывы и финансы. `ai_table_costs` предоставляет источник P&L. `platform_factory` читает атрибуты категорий и отправляет черновики в `mp_actions`. События задач передаёт ядро.
- **Проверка.** `test_ai_tables*`, `test_platform_factory*`, `test_platform_editor*`, Vitest таблиц, фабрики и редактора. Проверить версии, сохранение макета, сетку, формулу и ИИ-колонку с подставным ответом. Просмотр публикации выполнять в сухом режиме.

## 9. Новые продукты и комитет (`new-products`)

- **Назначение и экраны.** Воронка идей, поиск и отбор поставщиков, упаковка, образцы, запуск и ассортиментный комитет. Комитет поддерживает материалы, повестку, голоса, решения, протокол и контроль запуска.
- **API и код.** `/v3/new-products`, `/v3/assortment-committee`, `/v3/supplier-research`, `/v3/packaging`. `domains/platform_v3/{new_products,assortment_committee,supplier_offers,supplier_selection}.py`, `services/{committee_views,committee_launch,sku_launch,discovery_selection,supplier_selection}.py`. Интерфейс в `sections/new-products` и вкладке комитета в настройках.
- **Хранение и фон.** `ideas`, `discovery_searches`, `discovery_candidates`, `supplier_research_*`, `supplier_offer_versions`, `supplier_samples`, `assortment_meetings`, `assortment_votes`, `assortment_decisions`, `assortment_launch_plans`, `sku_launch_requests`. Этапы `discovery`, `lifecycle`, `forecast_quality`, `committee`. Исследования и генерация используют ИИ-очередь.
- **Параметры и права.** `launch.*`, `new_product.*`, расчётные начальные условия `unit.*`. `ideas.read/write`, `samples.read`, `suppliers.read/write`, ограничения ролей комитета, этапа решения и создателя.
- **Связи.** `sku_launch` создаёт или связывает SKU. `committee_launch` связывает план с задачами, закупками и расходами. `supplier_selection` хранит подтверждение отборов перед передачей в закупки. `supplier_research` использует ИИ-очередь и подтверждённые источники.
- **Проверка.** `test_assortment_committee*`, `test_committee*`, `test_supplier_selection*`, `test_sku_launch.py`, Vitest комитета и исследований. Проверить цепочку от идеи до решения и карточки запуска, включая права, пустые материалы и конфликт версии.

## 10. Маркетинг (`marketing`)

- **Назначение и экраны.** Размещения, авторы, недельная сводка и короткие ссылки. Расходы и переходы связываются с продуктом и площадкой.
- **API и код.** `/v3/marketing`, публичный переход `/go/{code}` в `platform_main.py`. `domains/platform_v3/marketing.py`, `services/{marketing,marketing_week,marketing_expenses,marketing_links,marketing_worker}.py`. Интерфейс в `sections/marketing`.
- **Хранение и фон.** `marketing_creators`, `marketing_placements`, `marketing_placement_items`, `marketing_expense_links`, `short_links`, `short_link_clicks`, `short_link_days`. Этап `marketing` и фоновое сохранение перехода из ASGI.
- **Параметры и права.** Собственных ключей `calc_settings` у размещений нет. `marketing.read/write`, связанные расходы и результаты показываются с учётом финансового доступа.
- **Связи.** `marketing_expenses` читает и связывает строки журнала. `marketing_links.public_target` обслуживает публичный редирект с ограничением частоты и использованием каталога.
- **Проверка.** `test_platform_v3_marketing.py`, Vitest размещений. Проверить сводку, связь расхода, срок ссылки и публичный редирект по локальному адресу.

## 11. Магазин и API (`shop`)

- **Назначение и экраны.** «Настройки → Сайт и API / Интернет-магазин» управляет профилями, карточками, категориями, ценами, остатками, фидами и ключами доступа.
- **API и код.** Администрирование под `/v3/settings` и `/v3/product-tags`. `/public/v1` публикует каталог, категории, отзывы, остатки, метаданные и CSV/YML. Роутеры `domains/platform_v3/{site,shop}.py` и `domains/public_site.py`. Сервисы `site_api`, `site_credentials`, `shop`, `shop_feeds`. Интерфейс в `sections/settings/{Site*,Shop*}`.
- **Хранение и фон.** `api_clients`, `api_client_usage`, `site_products`, `site_categories`, `shop_products`, `site_hidden_reviews`, `site_profiles`. В ASGI `flush_usage` сохраняет использование ключей. Снимки склада и карточек поставляют другие блоки.
- **Параметры и права.** `site.*`, `shop.*`. Внутри платформы `site.read/write`, в публичном API — ключ, доступные scopes, лимиты и состояние ключа.
- **Связи.** `site_api` и `shop` читают данные SKU, отзывы и остатки 1С. Внутренняя цена опирается на факты площадок или каталог в зависимости от профиля.
- **Проверка.** `test_public_site*`, `test_platform_site*`, `test_shop*`, Vitest вкладок сайта. Проверить публикацию на фикстуре, область ключа, фиды и отсутствие неразрешённых полей в ответе.

## 12. Площадки (`marketplaces`)

- **Назначение и экраны.** Загрузка WB, Ozon и Яндекс Маркета, статусы потоков, источники и сроки готовности фактов. Настройки видны во вкладках «Интеграции» и «Синхронизации», результаты поступают в продажи, финансы, товары и склад.
- **API и код.** `/v3/settings` для интеграций, потоков и статусов, `/v3/sales` для отчётов площадок. `connectors/{http,marketplace_work,yandex_market,ozon_readonly}.py`, `services/{marketplace_work,marketplace_capture,marketplace_work_reports,facts_v3,stream_health,wb_finance_import}.py`.
- **Хранение и фон.** `marketplace_accounts`, `marketplace_sync_streams`, `marketplace_sync_jobs`, `marketplace_sync_pages`, `marketplace_offers`, `marketplace_facts`, `marketplace_snapshots`, `stream_checkpoints`, `fact_sku_day`. Этапы `marketplace`, `facts_v3`. Есть отдельный планировщик `apps/worker/marketplace_cron.py`.
- **Параметры и права.** `sync.stale_hours`, `sync.settle_days`, `prices.wb_promo_days`, `prices.ozon_promo_hours`. `integrations.read/write`, проверки кабинета и площадки, ограничения интервала в `SafeHTTPClient` и коннекторах.
- **Связи.** `marketplace_capture.finish_capture` переносит сохранённые страницы в факты. `facts_v3.tick` строит дневную витрину. `offer_units` из товаров обеспечивает сопоставление. Отчёты берут покрытие через `marketplace_work.coverage`.
- **Проверка.** `test_marketplace_{work,capture,content}.py`, `test_yandex_market.py`, `test_wb_finance*`, `test_promo_items_ms4.py`. Использовать только фикстуры. Проверить идемпотентность повторного применения страниц, курсор, пустые окна и обработку лимита.

## 13. Ядро платформы (`core`)

- **Назначение и экраны.** Вход, аккаунты, профиль, роли, права, параметры и справочники, уведомления, импорты, диагностика и фоновые очереди. Оболочка хранит навигацию, вкладки и панели. Перенесённые части оболочки находятся в `shell/Workspace*` и `shell/useWorkspaceShell.tsx`.
- **API и код.** `/auth/local/login`, `/auth/logout`, `/v3/auth`, `/v3/me`, `/v3/settings`, `/v3/jobs`, `/v3/events`, `/v3/imports`, `/v3/search`, `/v3/health`, `/notifications/*`. `platform_main.py`, `main.py`, `security.py`, `services/{local_auth,role_policies,notification_inbox,platform_snapshots,calc_settings,system_health}.py`. Интерфейс в `shell`, `sections/settings`, `sections/imports`, общие компоненты в `experience` и `ui`.
- **Хранение и фон.** `local_accounts`, `platform_user_prefs`, `platform_login_attempts`, `role_policies`, `access_policies`, `audit`, `platform_calc_settings`, `platform_read_snapshots`, `platform_data_versions`, `outbox_events`, `worker_cycles`, `platform_system_health`. Снимки, `digests`, `personal_delivery`, `system_health`, heartbeat и доставка событий.
- **Параметры и права.** `watch.*`, `display.*`, публикуемые значения `sync.*`. Сессия и область видимости устанавливаются API. Управление пользователями, разрешениями и интеграциями ограничено отдельными правами. `calc_settings.can_write` проверяет доступ к записи параметров.
- **Связи.** `platform_snapshots.compute` вызывает витрины работы, продаж и финансов. `platform_main.create_app` соединяет их с общим роутером и публичным магазином. `audit.log`, `require`, `db_session` и `calc_settings.get` являются точками интеграции с бизнес-блоками.
- **Проверка.** `test_platform_api_core.py`, `test_platform_snapshots*`, `test_worker_cycle.py`, `test_platform_roles_e13.py`, `test_openapi_snapshot.py`, Vitest оболочки. Проверить вход/выход, обновление сессии, доступ к разделам, очередь и доступность снимка. Эксплуатационные процедуры описаны отдельно. [Эксплуатация](OPERATIONS.md)

## 14. Справка (`help`)

- **Назначение и экраны.** `/help`, статьи и контекстная панель, подсказки полей и «Настройки → Инструкция». Операционная база знаний команды относится к работе.
- **API и код.** Встроенные статьи платформы читаются из `help/articles`, `help/content.ts`, `help/Help.tsx` и `sections/settings/guide-*`. Командные документы запрашиваются через маршруты раздела команды, административные проверки — из `domains/platform_v3/admin_knowledge.py`.
- **Хранение и фон.** Статьи и иллюстрации справки поставляются со сборкой. Серверные знания используют `knowledge_documents` и `knowledge_versions`. Отдельного этапа воркера для встроенной справки нет.
- **Параметры и права.** Собственных ключей `calc_settings` нет. `help/access.ts` фильтрует темы по роли и доступу к экрану. Права на документы проверяются серверными маршрутами.
- **Связи.** Оболочка вызывает `HelpCenter`, `SectionHelp` и `helpCommands`. Формы используют `FieldHelp`. Инструкция в настройках строит шаги по доступным разделам.
- **Проверка.** `test_document_coverage.py`, Vitest в `help` и `PlatformGuide.test.tsx`, `pnpm --dir apps/platform help:coverage --strict`. Открыть справку из раздела и проверить доступность связанных шагов, переходы на экраны и иллюстрации.

## Маршруты и данные после вывода прежнего интерфейса

`apps/api/main.py` монтирует `/v3` и действующие маршруты совместимости. Личный вход, inbox, ассистент и дайджест вызываются из оболочки напрямую. Ассистент читает совместимые витрины с правами текущего пользователя. Сохранены URL изображений дизайна и загрузок вложений, записанные в данных и возвращаемые клиенту. Маршрут приёма остатков 1С — `POST /api/integrations/onec/stock`. Публичные маршруты магазина, коротких ссылок и медиа монтируются в `apps/api/platform_main.py`.

Часть v3-адаптеров переиспользует декларации роутеров доменов с отдельными префиксами. Внешнюю доступность задаёт монтирование в приложении. Воркеры и Telegram используют сервисы ядра.

Реестр `apps/api/model_registry.py` подключает все модели таблиц при запуске API и Alembic. Схема сохраняет исторические записи. Перечень операций и таблиц пакета приведён в [отчёте LEG](reports/LEG.md).
