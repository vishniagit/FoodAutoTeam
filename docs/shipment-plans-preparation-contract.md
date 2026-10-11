# Внутренние планы поставок на площадки: подготовка 57

Статус: независимая подготовка реализована и проверена; модуль не подключён. Основание — исходный13.5. Реальные распределения по регионам, коэффициенты приёмки, свободные слоты, создание FBW/FBO в кабинетах и маркировка требуют внешних источников и сюда не входят.

## Существующая реализация и новый объём

`domains/planning.py` рассчитывает спрос и закупки; `services/inventory.py` и `domains/supply.py` учитывают физический запас, партии, приёмку от поставщиков и FEFO. Их данные и действия не заменяют регистрацию поставки на склад площадки. Новый реестр фиксирует только явно введённый внутренний план и ручные декларации отправки/приёмки.

Новые независимые модели до разрешения интеграции: `ShipmentPlan` — текущая редакция и целочисленные накопленные количества; `ShipmentEvidence` — неизменяемая цепочка create/revise/declare_sent/declare_accepted/cancel. Исторические факты не восстанавливаются из updated_at. Приёмка после изменения/архивирования SKU требует текущего sku_version CAS и отдельного acknowledge_historical_basis=true; оригинальная sku_version в отгруженном плане остаётся frozen. Новый план/редакция/отправка требуют текущего источника SKU; отправленный план нельзя перепривязать.

План: tenant/SKU и версия SKU, канал WB или Ozon, ручные названия склада отправки/назначения и аккаунта, необязательное описание заявленного слота, planned_day, planned_units1..10000000, обязательные source_ref/source_note, version. Названия не являются идентификаторами подтверждённого склада или кабинета. Отсутствующий слот остаётся null, не становится забронированным.

Декларации: положительное целое приращение количества, observed_on не позже UTC сегодня, source_ref/source_note. Накопленные ограничения `accepted <= sent <= planned` проверяются атомарно. `accepted_final=true` явно завершает только уже заявленную отправленную когорту; нулевое приращение допустимо только для такой итоговой приёмки и при sent>0. После неё отправка и приёмка заблокированы. Если итоговое accepted<sent, в той же транзакции создаётся внутренняя задача логисту и фактический TaskTransition создания: сверить ручные основания, без финансовой оценки или утверждения физической недостачи. UUID replay не создаёт вторую задачу. Отправка и приёмка не меняют SKU.stock, Receipt.remaining, FEFO, InventoryIssue или учётные документы. После первого sent плановые параметры не редактируются; отмена возможна только до отправки. До explicit final разница sent-accepted обозначается как ещё не заявленная приёмка. После explicit final это расхождение ручных деклараций для внутренней сверки, не подтверждённая недостача площадки.

## Права и API

Чтение: catalog.read и procurement.read. Изменение: дополнительно procurement.write и фактическая роль logistician/head/admin; buyer читает. Это отдельное логистическое действие, не расширяющее procurement.order.write. Все запросы ограничены tenant; DTO не содержит финансовых полей, скрытых источников или сырого user subject.

Предлагаемые пути: GET `/shipment-plans` (25, максимум100, cursor, SKU/channel/status); GET `/shipment-plans/{id}`; POST `/shipment-plans`; PUT `/shipment-plans/{id}`; POST `/{id}/sent`, `/{id}/accepted`, `/{id}/cancel`; GET `/{id}/history` (25); GET `/shipment-plans/evidence/{id}`. При создании нужны sku_version и UUID, при изменении — version, sku_version и UUID. Тело строгое, без неизвестных ключей; числа StrictInt, bool/float запрещены.

Записи сериализуют источники в порядке SKU → plan. SQLite получает write lease до чтения, PostgreSQL — реальный row lock; parent no-op CAS сохраняет исходную редакцию SKU. UUID replay проверяет текущие права и bounded/hash-verified исходный snapshot до текущих CAS: идентичный запрос возвращает оригинальный факт даже после изменения источников, изменённое тело409. Currentness источников показана отдельно и не переписывает frozen evidence. Сервис не commit; роутер завершает одну атомарную транзакцию.

Metadata SQL не выбирает JSON/тексты источников. Exact/history JSON ограничены16KiB до декодирования; hash/предыдущая запись проверяются без ложного утверждения проверки всей цепи. Плановый объём и факты — integer, никаких оценок денежных расхождений. Template вне Alembic versions устанавливает/удаляет только две новые таблицы и SQL immutable guards; populated downgrade отказывается до DDL. Shared Base/env/main/worker/live DB не меняются.

## Границы приёмки

Тесты: роли/tenant, strict количества/даты, stale SKU/plan CAS, UUID replay/изменённое тело, частичные декларации и все суммы, rollback, concurrent sent/accepted, immutable SQL UPDATE/DELETE, JSON cap/metadata projection, отсутствие изменений stock/Receipt/Issue/Audit/Outbox. Native PostgreSQL при наличии изолированной схемы, никаких утверждений о реальной площадке/броне/движении.

Следующий UI после отдельного разрешения: явный SKU25/exact и ручные названия, без первого автоматически выбранного товара/склада; unknown UUID удерживает frozen параметры, допустим только идентичный retry. Confirmed write требует полного перечитывания current/history before unlock. Внешние слоты/остатки unknown. Optional Receipt/forecast references отложены до отдельного контракта точной версии/hash; источник количества никогда не выдумывается.

## Фактическая проверка подготовки

26 focused SQLite/API tests passed1.80s: десять ролей, strict quantities, partial/final/zero-final, tenant/UUID replay, stale current SKU/archive + explicit historical acknowledgment, original frozen source, плановое/фактическое CAS, read-only page25 metadata SQL без источников/JSON, current-head integrity, oversized snapshot reject, immutable SQL guards/populated downgrade, task+transition+evidence rollback. Первый fixture запуск не зарегистрировал BusinessCalendar до create_all; явный импорт исправил fixture. Тестовая HTTP SQLite fixture затем получила StaticPool/check_same_thread false, без изменения приложения. Starlette TestClient выдаёт существующее предупреждение httpx; это не подтверждение внешнего транспорта.

3 actual native PostgreSQL tests passed2.70s в disposable shipment_test_UUID схемах: frozen template metadata drift0/SQL UPDATE+DELETE reject/populated downgrade; competing sent CAS200/409 и итог только7 units; независимый SKU writer блокируется55P03 до сохранения, после commit old UUID replay сохраняется, archived/current version acceptance с explicit historical acknowledgment создаёт одну task и один TaskTransition. Собственные схемы удалены; shared test server не остановлен/не изменён. SKU.stock осталось100, никаких Receipt/InventoryIssue изменений.

Ruff для шести новых model/service/domain/template/test файлов clean. Shared Base, env, реальные migration versions, main, worker, live slimteam.db и UI не изменялись. Это prep, не интеграция/общий release/проверка реального кабинета/слота/склада. Сопоставимая история финансовых расхождений/маркировки/претензий требует следующего контракта, не имитируется.

## Изолированный интерфейс57

NEW ShipmentPlansWorkspace({user,notify?})/CSS module: явный общий bounded SKU25/exact; без выбора первого товара. План/list/history читаются25, exact текущий план перед действиями; склад/аккаунт/плановый день/количество/площадка вводятся вручную, slot optional null. Sent/accepted записываются приращениями, final и historical acknowledgment отдельные чекбоксы. Buyer readonly; архив/исходная SKUversion сохраняются в основании, picker не обновляется молча. Human copy разделяет незаявленный итог/итоговую ручную приёмку/внутреннюю задачу, никаких сумм/реального кабинета/stock moves.

Unknown UUID только идентичный retry, никаких reread/context changes до известного результата. После подтверждения требуется успешное current+history+list чтение; partial failure оставляет lock. Parent/editor синхронные ref fences защищают same-stack переключение контекста до рендера. Equal-new User reference и mutable роли/permissions останавливают late state/notify/следующие запросы. Literal источники JSXбезHTML.15focused UI tests PASS2.00s; globalTS/scopedESLint0/0. Общий mounted frontend/production/build этим не заявлен. Root отдельно подготовил shared Base aliases/env/actual57head; новые fixtures проверены послеalias: combined54+57SQLite56PASS3.23s/native8PASS4.82s; я liveDB/actual migration не применял.
