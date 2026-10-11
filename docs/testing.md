Актуальная версия: **0.60**, схема `c960258aebe0`. Подключены личная очередь,
автоматические отчёты, политики доступа и предпросмотр хранения персональных данных.
На обзоре — быстрые переходы по правам роли. Полный frontend: **1069 тестов / 84 файла PASS**;
TypeScript, ESLint199/0/0 и production build прошли. Финальная браузерная проверка
подтвердила подключение экранов и мобильную ширину390px без горизонтального скролла.
Вся backend collection3446 проверена: итог3439PASS/7skip после повтора двух
исправленных модулей тестовых дат. Первичные ошибки и повторные отчёты сохранены;
рабочая логика API не менялась при исправлениях.
[Текущие доказательства и ограничения](operations-v60.md).

Ниже сохраняется история предыдущих этапов; их слова «текущий» относятся к дате записи.

Текущий подключённый слой0.57: условия поставщиков, финансовый маппинг, диалоги и
планы отгрузок. Live schema/drift/native restore/browser проверены; чистый полный
backend57 ещё требуется. Подробности: [operations57](operations-v57.md).

# Проверка и приёмка

Текущий внутренний срез v0.53 подключён: платёжные планы заказов, ручная сверка выплат/поступлений и запуск draft SKU с резервом кода в каталоге/CSV/XLSX. Рабочая миграция c953be237470/drift0; frontend934/76, production build, PostgreSQL restore55 таблиц/60 защит и browser/mobile прошли. Общий backend53 выполняется; прошлый backend50:2704 passed/176 skipped/0 failed. [Актуальные проверки и ограничения](docs/operations-v53.md). Подготовка54–56 пока не подключена.

Текущий внутренний срез v0.50 подключён: источники и владельцы полей SKU, RACI, bounded отзывы/контент/идеи, версии настроек правил и журнал переходов задач. Frontend870/73, lint176/0/0, production build и native PostgreSQL restore45 таблиц/54 защит прошли. Рабочая миграция c950eb904140 применена без сброса; полный backend50: 2704 passed/176 skipped/1457.37s, ошибок нет. [Актуальные проверки и ограничения](operations-v50.md). Результаты прежних версий ниже сохраняются как исторические.

Локальная v0.42 проверена: full backend2364 passed/124 skipped/1218.88s; full frontend673/64 файлов/27.10s; TypeScript/production build PASS, ESLint158/0/0 (после CSS-only правки160/0/0). CRM/Designer/образцы bounded чтения, месячные отчёты и ручная проверка качества прогноза подключены; actual PostgreSQL/restore30 tables38 guards, browser/mobile и backup подтверждены отдельно. Схема b618cd430f27. [Доказательства v42](operations-v42.md). Автоматический запуск и трудозатраты v43, история дизайна v44 и журнал задач v45 подключены следующими этапами; их проверки приведены в отдельных operations-v*.md.

Локальный этап **v0.41 проверен**: full backend2136 passed/98 skipped/1010.64s; full frontend581/58 файлов/27.19s, TypeScript/ESLint149/0/0/production build PASS. Пять новых фактических PostgreSQL проверок, browser proof и backup41 подтверждены отдельно; схема5f19 без миграций. [Проверки v41](operations-v41.md). Следующий локальный этап v42 описан отдельным результатом выше.

Локальный следующий этап **v0.39 проверен отдельно**: supplier directory/quotes и Markdown UAT; backend subset72/2 skip, mixed PG/SQLite24 (3 actual native), full web513/53, TS/lint142/0/0/build PASS. Full backend2008/90 относится к v38. Schema5f19/drift0/backup39; [evidence v39](operations-v39.md). Scoped forecast v41 проверен отдельным следующим этапом; в результаты v39 не включён.

Локальная v0.38 проверена: **full backend2008 passed/90 skipped/921.21s**, одно прежнее предупреждение Starlette/httpx, завершён06:15. Full frontend478/51files21.96s, TS/lint139/0/0/build PASS. Предварительный subset40/1skip26.54s пересекается с full и не складывается с ним. [Журнал v38](operations-v38.md). Подготовленные v39/v40/v41 tests не входили в collection v38.

Отдельные подтверждения v38: native1/4.03s +roundtrip15, readonly production4screenshots/no business saves, OpenAPI/drift0 и проверенный backup SHA `fa48eeba7178f04c1538ae4fcf4997e0a5bf19dc9ebf5adc334727aacc8e0469`. Нового native restore-v38 не заявляется; restore-v36 остаётся историческим evidence. PG5276 остановлен штатно06:10. Ограничения designer viewport и корпоративной приёмки приведены в operations-v38.

Локально: pytest, TypeScript, Next build, Alembic check, обновление/откат миграций на временных базах и восстановление SQLite. Есть проверки всех ролей на финансовые API, изоляция tenant, версии и CAS, контрольные суммы, копеечное распределение, unknown finance, идемпотентность, outbox rollback/50 alerts, MOQ/годность, safety reviews, content reset и AI policy. Данные тестов синтетические; они не являются эталонной неделей клиента.

PostgreSQL: четыре серверных теста (деньги/миграции/immutable audit, конкурентный scheduler, concurrent доставка/агрегация, global/tenant quality scan). Без TEST_DATABASE_URL они пропускаются. Для v0.24 на portable PostgreSQL 17.11 все четыре прошли, свежая schema прошла head→base→head `dbe14c7c2a10`, отдельно native pg_dump/pg_restore сохранил synthetic строки/Decimal/append-only guards. Воспроизводимый runner и evidence: [postgres-local-validation.md](postgres-local-validation.md), [postgres-restore-validation.md](postgres-restore-validation.md). CI предоставлен, но hosted прогон не подтверждён. Docker/Redis/реальный OIDC e2e и production restore остаются отдельной приёмкой.

Браузерная проверка v0.3: P&L с synthetic fixture, calculator (500−200−150−50−30=70 ₽), создание demo-поставщика, проверка доступа дизайнера к меню, адаптивные размеры. Скриншоты в artifacts/. Это smoke, не полное автоматическое e2e покрытие.

Перед запуском компании:
1. Contract fixtures записать с настоящих read API, удалить ПДн и секреты; зафиксировать дату и версию схемы. Чужие GitHub SDK не заменяют официальную схему.
2. Финансист вручную подтверждает закрытую неделю: суммы/количества, возвраты, поздние коррекции, стоимость партий и распределение overhead. Авторасчёт совпадает до согласованного допуска.
3. История продаж покрывает stock-out, сезонность и акции; бэктест MAPE разделяет train/test по времени.
4. AI eval: реальные обезличенные 200 отзывов, safety recall, NER recall ≥98% на размеченном корпусе, quote extraction source evidence, source-number assertions. Пока метрики не измерены.
5. UAT по восьми ролям из docs/uat/, производительность и контрольный период параллельно старому учёту, затем подпись go/no-go.

## Drift job

Требуется после настройки stage: read-only вызов выбранных методов на песочницах/разрешённых кабинетах → schema compare → внутренний alert. Не включать сетевой cron с отсутствующими токенами или неизученными sandbox URL. Исходные API WB/Ozon/Б24 могут измениться; схема теста не должна молча игнорировать исчезнувший обязательный идентификатор.

## Проверка v0.4 (2026-10-05)

87 passed, 3 PostgreSQL checks skipped (TEST_DATABASE_URL не задан). Typecheck, production build и alembic check успешны. Новые тесты: tests/test_inventory.py. Браузерный smoke: частичная приёмка 40/100 с 2 брака, FEFO подбор 5, внутреннее списание 5, остаток партии 33; мобильная форма 390×844. Скриншоты artifacts/inventory-v04.jpg и artifacts/receipt-mobile-v04.jpg. Backup artifacts/backups/slimteam-v04-verified.db проверен восстановлением в память, integrity_check=ok.

## Проверка v0.5 (2026-10-05)

104 passed, 3 PostgreSQL checks skipped (TEST_DATABASE_URL не задан). Новые проверки в tests/test_team.py: десять ролей, CAS назначения/перехода, self-claim, запрет перехвата, deactivation/session revocation, смена роли/привязки, tenant-изоляция, сохранение старых задач миграцией и запрет отката с реестром. Браузер: создан синтетический сотрудник demo:buyer, задача назначена при создании, затем переведена в работу из профиля закупщика, персональная нагрузка 1. Проверена мобильная форма 390×844; screenshots artifacts/team-v05.jpg, task-assignee-v05.jpg, team-form-mobile-v05.jpg.

Финальные typecheck, production build и alembic check успешны. После SQL-агрегации персональной нагрузки повторно прошли все 17 тестов команды. Резервная копия artifacts/backups/slimteam-v05-verified.db проверена восстановлением в память, integrity_check=ok.

## Проверка v0.6 (2026-10-05)

122 passed, 3 PostgreSQL checks skipped (TEST_DATABASE_URL не задан). Typecheck, production build и alembic check успешны. Новые tests/test_crm_design.py: 18 проверок прав десяти ролей, владельцев, tenant, стадий/причин, Decimal, задач, CAS, PNG/CRC/лимита распаковки, транзакционного отката и миграций без потери прежних записей. Непустые CRM/design таблицы защищены от downgrade.

Браузерный smoke: сохранён PNG 1200×1500 из canvas, макет отправлен и утверждён; задача согласования создана и закрыта. Запланированный звонок CRM создал задачу, статус отражается в истории. Мобильная студия 390×844 без горизонтального переполнения документа. Скриншоты artifacts/crm-v06.jpg, designer-v06.jpg, designer-editor-v06.jpg и designer-mobile-v06.jpg. Это ручной smoke на синтетических данных, не полный e2e/UAT компании.

Обновлён packages/shared-types/openapi.json. Backup artifacts/backups/slimteam-v06-verified.db восстановлен в память, integrity_check=ok, в том числе бинарные PNG и CRM. Экспорт утверждённого демо-макета: artifacts/design/granola-card-v06.png. Один известный warning Starlette об устаревающем httpx TestClient остаётся; зависимости не менялись.

## Проверка v0.7 (2026-10-05)

160 passed, 3 PostgreSQL checks skipped (TEST_DATABASE_URL не задан). Typecheck, production build и alembic check успешны. Новые tests/test_parallel_approvals.py (7), test_samples.py (13), test_workload.py (16) и test_v07_migration.py (2): порядок/конкурентные решения, версии, роль, откат финальной проверки SKU, образцы/задачи/назначение, денежные данные не затронуты, видимость десяти ролей, границы периодов, UTC и tenant-изоляция. Миграция bb5a55b78099 сохраняет старые маршруты последовательными, допускает безопасный откат без новых данных и блокирует потерю образцов/параллельных маршрутов.

Браузерный smoke: полностью проведён демонстрационный образец до принятия с оценками всех трёх критериев; задачи фаз и согласования закрыты. Параллельный маршрут head+product_manager утверждён двумя профилями, после первого решения остаётся pending. Отчёт нагрузки показывает 15 активных задач, одну просрочку и распределение по назначенным сотрудникам. Скриншоты artifacts/samples-v07.jpg, parallel-approvals-v07.jpg, workload-v07.jpg. Браузер загружает свежий API после перезапуска; query-period исправлен и покрыт тестами.

OpenAPI обновлён. Backup artifacts/backups/slimteam-v07-verified.db проверен восстановлением в память, integrity_check=ok. Это локальные синтетические проверки, не подтверждение production-конкурентности или завершения полного блока 10/14.

## Проверка v0.8 (2026-10-05)

218 passed, 3 PostgreSQL checks skipped (TEST_DATABASE_URL не задан). Typecheck, production build, alembic check и экспорт OpenAPI успешны. Новые проверки: test_planning.py (16), test_radar.py (24), test_task_types.py (16), test_v08_migration.py (2). Проверены tenant/роли, отсутствие финансовых полей планирования, отсутствие записей предпросмотра, исключение дефицита, MAPE/MAE без будущих наблюдений, поправки, предел срока годности, Decimal-округление вкладов, пропущенные оценки, версии настроек, назначение и сохранение снимка чек-листа.

Браузер: недостаточная история блокирует рекомендацию закупки; политика радара сохранена как версия 1, исходный балл идеи 61.50 объясняется шестью вкладами. Создана демонстрационная задача stock_low, отмечен первый пункт, версия 2. Скриншоты artifacts/planning-v08.jpg, radar-v08.jpg, task-types-v08.jpg, task-checklist-v08.jpg. Это smoke, не полное e2e/UAT.

Миграция a7cd7885aa9e сохраняет старые задачи и защищает от отката с новой политикой/чек-листами. Backup artifacts/backups/slimteam-v08-verified.db восстановлен в память, integrity_check=ok. PostgreSQL-конкурентность и качество прогноза на реальной истории компании пока не подтверждены.

## v0.9

279 passed, 3 skipped (PostgreSQL), одно существующее предупреждение Starlette/httpx. Добавлены 61 проверка: договоры (13), карантин (15), настройки/сводка (30), миграция (3). Проверены роли, организация, CAS, защита FEFO и атомарность транзакций, ручные цитаты и неизменяемость подписанного договора, временные границы сводки, откат миграции без потери старых партий и запрет потери новых записей. Браузер: contracts-v09.jpg, quarantine-v09.jpg, notifications-v09.jpg; создание/согласование договора, карантин/снятие и сохранение тихих часов. TypeScript, production build, Alembic check и OpenAPI успешны. Backup v09 проверен восстановлением.

## v0.10

378 passed, 3 skipped PostgreSQL, одно прежнее предупреждение Starlette/httpx. Новые проверки: 40 календарь, 33 пищевые сведения, 19 списания, 7 общая интеграция/миграция; суммарно +99 новых сценариев. Работающий снимок SLA, available/physical stock без двойного вычета, rollback и защита миграции. Browser: calendar-v10.jpg, food-specs-v10.jpg, disposal-v10.jpg. Согласование списания в живом демо заблокировано auto-review: заявка в ожидании решения не исполнена; полный цикл проверен тестами временной БД. Production build/TS/Alembic/OpenAPI успешны, backup с restore-check.

## v0.11

428 passed, 3 PostgreSQL skipped, одно прежнее предупреждение Starlette/httpx. Проверки новых общих review, несовместимости ролей, tenant/CAS, снимков после изменения полей, защиты pending-уникальности/миграции; рабочее50%/просрочка/эскалация, календарные края, дедупликация/rollback и helper автоматических задач. Первый полный прогон выявил неточное изменение метаданных календарной метрики workload; семантика поправлена, второй полный прогон успешен. TypeScript/build/Alembic/OpenAPI успешны. Backup v11 проверен восстановлением. Браузер сохранил ожидающую демо-заявку договора и показал снимок версии; решение/подписание не выполнялись.

## v0.12

496 passed,3 PostgreSQL skipped,одно прежнее предупреждение Starlette/httpx. Пороговые маршруты, tenant/права/CAS, привязка версии политики, обязательные проверки пяти доменов, атомарное использование разрешения и откат, подписания без обхода, текущая плановая оценка нормативов и миграция без потерь. Build/TS/Alembic/OpenAPI успешны; backupv12 проверен восстановлением.

## v0.13

551 passed,3 PostgreSQL skipped,одно прежнее предупреждение. Вложения/назначение/tenant/CAS/дедупликация/повреждение файла/откат, SVG/переполнение/источник и согласование, ручные правила атрибутов/факты/версии/модерация, безопасная миграция. Первый прогон выявил устаревшие фикстуры; повтор полностью прошёл. Backupv13 проверен восстановлением; браузер показывает демо-черновик SVG и блокировку утверждения неполных сведений.

## v0.14

594 passed,3 PostgreSQL skipped,одно прежнее предупреждение. Frozen forecast/replay/корректировки/доступ, lot cost/Decimal/точное распределение/финансовые права/история/CAS/откат, сравнения/idempotency/снимки/замеры/нехватка экспозиции и миграция. TS/build/Alembic/OpenAPI успешны; backupv14 прошёл проверку восстановления.

## v0.15

655 passed,3 PostgreSQL skipped,одно прежнее предупреждение. DRY/CAS/rollback/порог в обе стороны/нулевая база/совместимость bindings; словарь/replay/цитаты/дедуп идеи; срезы/финансовые права/формулы/контрольная сумма/свежесть; защита миграции восьми таблиц и порога. TS/build/Alembic/OpenAPI успешны. Демо-срез P&L и анализ отзывов сохранены через браузер, backupv15 проверен восстановлением.

## v0.16

710 passed,3 PostgreSQL skipped,одно прежнее предупреждение. Сессии10, onboarding21, потоки19, миграция5: права/tenant/CSRF/UUID безхешей/немедленный отзыв/откат; сохранение старых cookie; свидетельства/CAS/срок; контрольные точки/дедуп/реальный новый импорт/защита финансов. TS/build/Alembic/OpenAPI успешны; backupv16 восстановлен для проверки. Браузер подтверждает список сессий, ручной режим реестра и неполный checklist организации.

## v0.17

786 passed,3 PostgreSQL skipped в общем SQLite-прогоне. Отдельно все3PostgreSQL-теста прошли на17.11 и миграции head→base→head3b2b2e1175c8 прошли. Worker-конкурентность проверена на реальном сервере; CI использует PostgreSQL16 и не был запущен удалённо. Замеры труда, точные integer-бюджеты/резервы/ошибки стоимости, актуальность prompt eval, guards миграций. TS/build/Alembic/OpenAPI/Ruff/ограниченный mypy прошли.15офлайн контролей успешны; backup17 восстановлен для проверки.

## v0.18 — промежуточная проверка

28focused:13queue,5migration,10existinginventory;27knowledge прошли. После исправления вызовов api в KnowledgeWorkspace TS/build успешны. Браузер показывает завершённый циклworker, пустую очередь и корректный пустой каталог знаний; artifacts/queue-v18.jpg, knowledge-v18.jpg. Полный прогон ожидает финальных integration-тестов worker.

Финальная проверка v0.18: 837 passed, 3 skipped (TEST_DATABASE_URL в общем прогоне не задан), прежнее предупреждение Starlette/httpx. Отдельно3PostgreSQL-теста прошли на17.11 и roundtrip до064c91825c4c.6новых integration-сценариев worker подтвердили независимость транзакций и восстановление. Backup18 проверен восстановлением.

## v0.19

904 passed, 3 skipped в общем прогоне, прежнее предупреждение Starlette/httpx. Новые проверки: retention28, assistant13, prompt runtime23, migration3. Отдельный PostgreSQL17.11: 3 passed и head→base→head75c70f31eea8. TS/build/Alembic/OpenAPI/Ruff успешны; backup19 восстановлен для проверки. Browser: assistant-v19.jpg показывает18 открытых задач и1SKU по запросу; retention-v19.jpg показывает0подходящих записей и выключенное удаление. Аудит цепочки и пустой план сохранены; бизнес-данные и история worker не удалялись.

## v0.20

964 passed / 4 skipped в общем локальном прогоне. PostgreSQL 17.11: четыре отдельные concurrency/isolation проверки + head/base/head; два новых evidence guards проверены UPDATE/DELETE. Backup20 SQLite восстановлен. Synthetic logical PG restore и safety tests описаны в postgres-restore-validation.md. Последующие подтверждённые результаты указаны ниже; этот исторический v0.20 срез не заменяет их.


## Подтверждённые локально v0.24–v0.25 (2026-10-06)

v0.24 общий API: **1158 passed / 4 skipped**, frontend: **42 passed**. Четыре PostgreSQL tests выполнены отдельно, вместе с roundtrip/guard proof/synthetic logical restore; рабочая SQLite не менялась, disposable базы удалены и owned серверы остановлены.

v0.25 head **ae7825934a51**: фокусные backend **87 passed** (BPMN/упаковка/история), ещё **3 main integration checks passed**. Новый DashboardHistoryWorkspace отдельно проверен **10 component/race тестами**: ручной POST, истинный повтор ключа, source CAS, финансовая редакция, смена пользователя/прав/revision, stale GET/POST и точные серверные money/delta. Общий API v0.25: **1256 passed / 12 skipped** за 433.15 с. После collection исправлена регистрация HTTP metrics и добавлено 5 regression tests: отдельно **33 focused passed** (28 прежних + 5 новых); общий count нельзя переписывать в 1261. Все 12 skips выполнены на PostgreSQL отдельно: 4 серверных concurrency cases + 8 migration cases. Frontend: **64 теста в 12 файлах passed**, ESLint **74 файла clean**, TypeScript/build прошли. Ruff/mypy9, Alembic drift/OpenAPI успешны. Backup `slimteam-v25-verified.db` проверен на integrity. PostgreSQL restore подтвердил 11 таблиц/10 guards; [подробная evidence](postgres-v25-validation.md). Рабочие бизнес-строки не изменялись.

Новые локальные проверки не являются эталонными корпоративными данными. BPMN fixtures подтверждают parser/staging/traceability, не исполнение/утверждение процессов компании; SVG/PDF/EAN fixtures подтверждают внутреннюю геометрию/версии, не CMYK/сканирование/типографию/GS1. Изменение исторического значения не доказывает эффект действий команды.

Следующее расширение тестовой инфраструктуры: повторяемые CI browser-сценарии ключевых ролей. HTTP benchmark role-dashboard/paged lists на фиксированном объёме добавлен в v0.26; его scope и результаты ниже. Существующие CUA smoke/component/race проверки сохраняют своё значение; browser <2 с и полное UAT пока не подтверждены. Контрактные API fixtures/drift jobs зависят от выбранных внешних систем, а golden финансовая неделя — от передачи и ручного подтверждения данных владельцами.

## v0.26 — проверено локально

XLSX staging использует ограниченный OOXML parser: inspect листов/заголовков, явный маппинг, dry preview, ручной apply существующих/новых SKU и suggested links. Контроль source/catalog hash, версии и повтор ключа не допускают молчаливого изменения источника. Общие v0.26 результаты указаны ниже; прежние v0.25 counts остаются историческим срезом.

`tests/test_role_dashboard.py` + `tests/test_digests.py`: **48 passed** за 39.08 с после финансовой оптимизации. Покрыты роли/tenant/отзыв прав, точные Decimal 100.01/69.99, атомарный rollback пары delivery/Notification и реальные concurrent SQLite scanners, переход локальных суток/ISO-недели, CAS и role/window dedup, отсутствие starvation в bounded batch. Новые проверки создают 10 001 несвязанный SKU и доказывают, что он не ограничивает небольшой ledger; пустой/overflow ledger не вызывает SKU SELECT, foreign/missing SKU остаётся unresolved. `tests/test_dashboard_history.py`: ещё **30 passed**; semantics/sourcehash/snapshot comparisons сохранились. Существующие notification_settings/worker_cycle/v20_worker перед подключением digest stage: **38 passed**. Эти пересекающиеся focused suites не суммируются в новый full count. Ruff четырёх файлов финансовой оптимизации прошёл.

Worker v26 выполняет `digests` отдельной Session/commit после scheduler/delivery/scan; stage error сохраняет только безопасный код и не отменяет commit другого этапа. Расписания выключены по умолчанию. Role-shared Notification содержит только разрешённый счётчик уведомлений; денежные значения находятся в защищённом delivery. Task updated_at — число обновлённых, не завершённых за период; текущие active/overdue и unread — snapshot, не вчерашний поток. Рабочие дни — настроенные weekdays, не официальный календарь; личные тихие часы не применяются.

Повторяемый benchmark:

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark_api --scale 10000 --iterations 20 --concurrency 4 --warmup 2 --role head --duration-limit 180 --output artifacts/benchmark-v26.json
```

Runner создаёт новый disposable SQLite fixture и собственный loopback API, не подключается к рабочей БД/серверу. Output path должен быть новым; родительская папка уже существовать. Лимиты запросов включены. Результат после исправления полного SKU load: tasks p95 **27.806 мс**, catalog **22.704 мс**, role-dashboard **31.870 мс**; все 60 измеренных и 6 warmup ответов HTTP 200, cleanup complete. Artifact: `artifacts/benchmarks/v26-head-10000-c4-finance-subset.json`. До оптимизации head dashboard p95 был 2038.307 мс; причина — загрузка всего каталога при пустом ledger. Процентиль: linear interpolation всех попыток, включая ошибки; scale 10 000 задач+SKU, 20 запросов/endpoint, concurrency 4, Python 3.12.14/Windows. Это HTTP latency synthetic SQLite на одном API процессе; не browser paint, PostgreSQL/multi-instance, production load или доказательство полного критерия 20.3 <2с. Общий API: **1349 passed / 19 skipped за 456.34 с**; отдельно PostgreSQL **4 server cases + 42 v25/v26 focused passed**. Frontend: **88 тестов в 15 файлах**, ESLint **80 файлов 0 ошибок/предупреждений**, TypeScript/build passed. Production-build browser smoke подтвердил XLSX upload/маппинг/readonly preview; apply заблокирован до ручного основания. Переход head→viewer скрывает финансовые карточки/навигацию, console errors 0. Это smoke, не полный корпоративный UAT. Backup v26 integrity ok; SHA256 `5ee2bbd0cde2bf40a0bfbd3575d6b7de37849bf85541a30a10d0edf6e1d1116a`.

## v0.27 — полный backend, frontend и PostgreSQL проверены

Head `f6a237bc8910` применён в live SQLite, Alembic drift отсутствует. Nullable JSON sections добавлена без backfill, legacy deliveries остаются SQL NULL. Digest snapshots включают sections в source hash; исторические записи не пересчитываются. Permission/scope redaction скрывает source hash и недоступные ссылки/значения. TOP/BOTTOM агрегирует Decimal revenue/profit по SKU через все даты/каналы/кабинеты периода; прежние записи сохраняют row basis. `test_digests.py`: **32 passed**; дополнительно worker/app/digest_sections **19 passed**. Периоды, current snapshot/registered stock, manual freshness, registered_at review time и отсутствие внешнего AI явно различаются.

Readonly export принимает явную выборку 1–500 SKU ID/version и проверяет tenant/CAS. `catalog.read` обязательно; cost доступна при finance.read **или catalog.write**, согласно прежнему product_dict, а не произвольному новому правилу. Writer: ID/артикул/название/категория/бренд/EAN/остаток/статус/версия/цена и optionalcost. Все cells inlineStr, в том числе EAN/деньги; нет формул/макросов/гиперссылок, ZIP_STORED, предел5МБ. Links/food/fullERP поля отсутствуют. Export→bounded parser→manual preview: **13 tests passed**. Смена session/selection инвалидирует export URL; это не подтверждение записи XLSX на диск.

Frontend: **98 тестов в 16 файлах**, ESLint **82 файла без ошибок/предупреждений**, TypeScript/build passed. Browser production-build smoke: viewer→catalog→подготовка7 товаров дала downloadlink, переход на head очистил URL/workspace; console errors0. Не подтверждены локальный путь файла/реальная ERP-сверка/UAT.

Отдельный PostgreSQL17.11: **40 focused** v26/v27/restore safety passed, затем **16 v27** повторно (включая новый PythonNone/SQLNULL), четыре existing server cases, disposable base/head roundtrip и restore **13 таблиц/12 UPDATE/DELETE guards** прошли. Наборы пересекаются и не суммируются в общий count. Owned DB удалены с OID-проверкой, сервер остановлен; [evidence](postgres-v27-validation.md). Полный backend: **1392 passed / 27 skipped за 532,84 с**. Четыре новые регрессии read-only coverage-инструмента прошли отдельно после collection. Пропущенные PG-кейсы выполнены указанными отдельными наборами.

SQLite backup v27: artifacts/backups/slimteam-v27-verified.db; восстановление в память/integrity_check=ok, SHA-256 57d2e3d12d2250663cb0e8a3b1b0ce4e72f1d1abffe9cf3c1145695cf79e43ac. Сохранены 26 задач, 7 SKU и 63 записи аудита.


## v0.29 — полный regression и production UI полировка (2026-10-06)

Backend full: **1530 passed / 51 skipped за 512,52 с**. v0.28 первоначально дал1441 passed / 34 skipped / 2 failed из-за tomorrow-параметров, вычисленных до перехода UTC-полуночи; failure-history сохранена в [operations-v28.md](operations-v28.md), v0.29 подтвердил исправление дат. Receipt evidence:38 focused passed (роль/tenant chain, EAN checksum/mismatch/missing source, PNG/JPEG bounds, Receipt/SKU CAS/no-op SKU guard, конкуренция/exact replay, audit rollback, неизменяемость, generic attachment denied). Allocation:30 focused passed (2–50 parties / 1–50 charges, integer cents/conservation, manual kg/source, stale basis/hash/key conflicts, tenant/rollback/options). Эти наборы входят/пересекаются с full; counts не суммируются.

Frontend full до полировки: **157 passed / 22 files**. После scoped CSS/локальных дат/подписей — **33 focused passed** (21 Allocation/Receipt/Operations + 12 Catalog pagination/export), TypeScript, ESLint трёх изменённых компонентов без замечаний и новая production-сборка прошли. Production read-only screenshot: `artifacts/lot-allocations-v29-polished.jpg`; root подтвердил визуальные отступы/поля. Фото/распределения в рабочей базе ради smoke не создавались. Это не приёмка всех аппаратных сканеров, физического склада или реальных финансов.

Отдельный portable PostgreSQL17.11: **96 migration/history/restore safety**, **10 search (5 SQLite + 5 PG)**, **4 legacy server tests**, disposable base→head/head→base→head и synthetic native dump/restore **18 tables / 20 guards**. Search и повторные focused-наборы пересекаются; первый 105 PASS / 1 search FAIL и первыйrestore cleanup timeout оставлены как failure evidence, успешный повтор/cleanup указаны в [postgres-v29-validation.md](postgres-v29-validation.md). Owned UUID-базы удалены после OID-проверки, сервер остановлен. Production WAL/PITR/offsite/RPO/RTO этим не проверены.

Backup `artifacts/backups/slimteam-v29-verified.db`: integrity_check=ok, SHA-256 `832d0b270073bdbf155e1522f4288fb104f8179aaecaaf1d676926db3a127b47`; сохранены 26 задач / 7 SKU / 63 audit / 271 WorkerCycle, обе новые evidence-таблицы пусты. Успешная схема/локальный тест не означают готовность production или 22 полных блоков. v0.30 находится в отдельной разработке.


## v0.30 — внутренние сигналы, камера и PostgreSQL (2026-10-06)

Полный backend: **1574 passed / 55 skipped**. Сигналы: policy CAS/права/tenant, недостаточные/устаревшие manual наблюдения, no-zero-imputation, immutable source/evaluations, worker dedup/fairness/atomic rollback, закрытие только собственных задач. PG обнаружил неверный date=VARCHAR bind business_date; исправлен Python date, focused после исправления **45 passed / 5 skipped**, реальные PG случаи выполнены отдельно. Общие и пересекающиеся focused counts не складываются.

Frontend: **193 passed / 25 файлов в двух полных повторных прогонах после camera fix**. Focused camera31 (11 controller +8 integration +12 receipt) и sales17 входят/пересекаются с full. TypeScript, ESLint101files0errors/0warnings, production build PASS. Сохранена failure history: первый full192/1 camera-start race, отдельный full192/1 ожидание signal history reload. Установка camera controller/subscriptions теперь layout lifecycle до взаимодействия с кнопкой; capability/media всё ещё вызываются только вручную. Не ослаблялись проверки stop/late-session/noPOST.

Mocks проверяют отказ permission, unsupported/insecure fallback, checksum/multiple-code отказ,5Hz/no-overlap/60sec bounds, late getUserMedia/detect, hidden/pagehide/unmount и equivalent-new-user/receipt-version cleanup. Cameraactive блокирует source refresh/preview/save; чтение кода сбрасывает прежний matched preview и не вызывает POST. Реальная камера и permission dialogue в браузере не проверялись.

В исторической production сборке03:43 новая layout logic включена; scoped SalesCSS03:46 новее этой сборки. Production-приёмка полировки выполнена позднее в UI-итерации v31 и отражена отдельными артефактами ниже, а не картинкой v0.29.

Portable PostgreSQL17.11: **108 migration/history/restore checks** и отдельный **42 API/concurrency/helper** набор прошли, existing server4/roundtrip/guards проверены. Synthetic native dump/restore сравнил20tables и22 прямых UPDATE/DELETE guards. Cleanupsource attempt1 SQLSTATE57014 после30s, bounded attempt2/60s повторно проверил тот жеOID и удалил ownedDB; обе UUID-базы удалены и server5020 остановлен. [Точная evidence и артефакты](postgres-v30-validation.md). Production WAL/PITR/offsite/RPO/RTO не проверены.

Backup `artifacts/backups/slimteam-v30-schema-verified.db`: integrity=ok, SHA256 `ac332704ed08cea19f931c9ada2bf586b8a6c2286a362a9debfaa9a82a115a82`. Прежние v0.31FoodSpecs/Packaging/picker17 focused/TS/scopedlint были промежуточной проверкой; итог полного frontend и production smoke UI-итерации v31 приведён ниже и не суммируется с v0.30.


## UI-итерация v31 — full frontend и production-проверка (2026-10-06)

**03:55:38: 224 passed /28files**. Предшествующий root Home-packaging run223/1failed сохранён: fixture не содержалаdesign.write для проверки формы этикетки; права fixture исправлены без ослабления runtime ACL. Full включает проверки общего picker, FoodSpecs/SVG-label/carton source CAS и late-session/role/blob guards; focused38 и прежниеcamera31/sales17 пересекаются с ним и не складываются.

TypeScript/ESLint **105files /0errors /0warnings**/production build **03:56 PASS**. Root CSS-only padding FoodSpecs/Preview после этого включён в повторную production build **03:58 PASS**. SalesCSS03:46 и form controls теперь визуально приняты в `sales-signals-v31-polished.jpg`; прежняя03:43 сборка остаётся историческим подтверждением своей версии.

Production readonly smoke: preview сигналов при отсутствии наблюдений, явный выбор пищевого SKU и параметрическая геометрия коробки. Новые SKU/политики/evidence и другие бизнес-записи не создавались и не менялись. После reload error logs `[]`; временный ECONNREFUSED при перезапуске сервера ранее зафиксирован и не скрыт. Просмотрены также `food-specs-v31-polished.jpg`, `packaging-v31-paged-preview.jpg`, `packaging-v31-geometry.jpg`. Это выборочная UI-проверка: реальная камера/permission dialogue, сохранение PDF на диск, все ролевые UAT и browser/production performance не подтверждены. [Сценарии и ссылки на артефакты](operations-v31.md).

Резервная SQLite-копия `artifacts/backups/slimteam-v31-ui-verified.db`: integrity_check=ok; SHA256 `b1933c0363dfbd6dbf383cb4b77627d5bd0c664f7baa3fea9914ad95dce3e04a`, повторно сверена;26Task/7SKU/65Audit/362WorkerCycle, head9bc721a4ef30. Новая схема v31 отсутствует; номер API/footer пока0.30. Backend fullv30 остаётся отдельным историческим результатом; дальнейшая v32 работа не объявляется проверенной этим разделом.


## v0.32 — полный прогон и экономика цены (2026-10-06)

Full backend **1634 passed /64 skipped**, **569.93s**, после6SQLite lock-race/private-hash fixes. Initial full остановлен около4% после review, не завершён; focused66 пересекается с full. Проверены CAS/tenant/financial redaction, точный ручной расчёт и исходники, неизменяемые evidence, привязка точной целевой цены и отдельного reverse target, отсутствие внешнего применения. Согласование остаётся отдельным серверным gate.

Full frontend **250 passed /30files**, TypeScript/ESLint **108files0errors0warnings**, build **04:12 PASS**, после русский copy review→согласование build **04:16 PASS**. ChangeReviews11 focused включены в полный прогон: manual/current vs stale/legacy, скрытие приватных values, finance-only proof, exact reverse CAS, bounded search без write и late User-reference/legacy metadata/source-conflict guards. Focused не суммируются.

PG **164/1skip** и после исправлений **98/1skip** пересекаются; native dump/restore **22tables/24guards**, roundtrip прошёл, dump251402bytes SHA0ffdea4a6b6c85a77e5953823be7742dabfd852ddd0692005dadcf68d3a5b265. CleanupSQLSTATE57014→bounded retry с исходнымOID успешен; обе UUID-базы удалены, сервер17096 остановлен. [Подробности](postgres-v32-validation.md).

Production readonly smoke блокировки при отсутствии policy и bounded ChangeReviews принят без создания settings/evidence/новых цен. Обновлённый price-economics-v32-polished.jpg просмотрен/принят04:21 на build04:16 с русским текстом и readonly no_config; change-reviews-v32-paged.jpg принят. Первоначальный price-economics-v32-production.jpg остаётся историческим. Это не полный real-money UAT/production-load proof. Backup artifacts/backups/slimteam-v32-verified.db integrityok, SHA7c3060039514b1178eac53f083f7bb06e456d179e8ee2b565f1db15cb34a6142 повторно сверена; headce2148d732a0,26Task/7SKU/65Audit/398WorkerCycle, обе economics tables0. [Все ограничения](operations-v32.md).

На момент collection полного v32 новые27 seasonal pure-тестов в него не входили. Последующий отдельный итог v33 ниже.

## v0.33 — сезонный прогноз: целевые backend и общий frontend (2026-10-06)

После разделения OOS/account coverage/censor overlap: **116 targeted backend passed /23.31s**, 7 файлов seasonal pure/planning/saved serialization/legacy planning/forecast/operations/calendar. Это не полный backend-v33: последний full остаётся v32 **1634 passed /64 skipped**. Frontend initial275 до 2 новых report-tests; final **277 passed /33 files /13.07s,04:28:45**. TS/build04:28 PASS; ESLint113 files0/0, Ruffall/scopedmypy9/secret scan0 PASS. Исходные 107 curated rows проверяются read-only, не перегенерируются.

Actual PostgreSQL `tests/test_seasonal_postgres.py`: **1 passed**, схемаheadce2148d732a0, business-date граница года, точные 7 дней/7 шт., будущая метка исключена, sku_version409 и frozen replay. Initial fixture failed доAPI из-за отсутствия обязательного price corridor; fixture исправлен, не runtime schema. Legacy4 server tests PASS отдельно. Owned server5808 остановлен, logs/data сохранены; production/real-source выводов нет.

Production04:29 readonly ST001: SalesDay 0, fallback/insufficient_data/0 observations/56 missing явно отображены, ручные поля пустые; POSTsave отсутствует, business writes 0, console errors 0. Просмотрены/приняты `artifacts/seasonal-forecast-v33-production.jpg` и `artifacts/season-profile-v33-production.jpg`. Это подтверждает честный empty-source flow, не обученную на компании модель или UAT всех ролей.

Backup `artifacts/backups/slimteam-v33-verified.db` integrityok, SHA256 `516e8248f04c52d749ef8cafa6151053f64ea18dc391d617d299c76d7eaf6f63`;26 Task / 7 SKU / 65 Audit / 423 WorkerCycle,forecast 0 / sales 0. Схема без изменений; API/footer0.33 и OpenAPI экспортированы. [Границы](operations-v33.md): толькоSKU bounded25; forecast/supplier lists пока full arrays; source caps50000/2MiB fail-closed; per-platform/external completeness и accuracy не подтверждены. v34 не mounted.

## v0.34 — подключённый риск поставки и7 historical schema-test failures (2026-10-06)

Head **81d642b8f2a1** применён, drift0/OpenAPI0.34. Full backend session81568 завершён: **1786 passed /70 skipped /7 failed,623.87s**. Ошибки7 старых v25/26/27/28/29/30/v32 schema-comparison tests: current Base содержит будущую supply-risk table/indexes, которых нет в исторической схеме. Test-only knownfuture filters исправлены в8 файлах; targeted **55 passed /57 PG skipped**. Это не новый full green; отдельные наборы не суммируются. SQLite backup-v34 готов и подтверждён ниже.

Frontend final **292 passed /34 files**, TS/build PASS, ESLint115 files0/0/Ruffall PASS. Первый run показывал 292PASS плюс 1 unhandled error (root mounted fixture не содержал as_of); исправлена тестовая подготовка, повтор прошёл чисто. Component14 focused пересекается и не прибавляется к full.

Actual PostgreSQL **9 passed** concurrency/migration; head→base→head проверил 12 immutable records. Native synthetic dump/restore сравнил 23 таблицы и 26 rejects immutable UPDATE/DELETE. [Report](../artifacts/backups/postgres-test-c1849fdaf87c4e60b796cd0438b99bf0.json): statuspassed, decimal_verified true, source/restore UUID-базы dropped_verified_oid с первой попытки. Dump255269bytes, SHA256 `ee21cb2a0ecf657290d1f19f7864c6e5918a80c8279f59385b07d996acc76eab`. Owned PG12312 остановлен, logs/data сохранены. Это logical synthetic restore, не production/WAL/PITR/offsite/RPO.

Production readonly [supply-risk-v34-production.jpg](../artifacts/supply-risk-v34-production.jpg) просмотрен/принят: ST001 expectedOct19→Oct22,horizon84, insufficient coverage явно, финансов/сохранения нет, console errors 0. Initial CUA datefill не коммитил React-state; native AX setValue исправил ввод, appfix не потребовался. Сценарные параметры не меняют реальную дату. Новый full green будет добавлен отдельно; следующая v35 этой проверкой не подтверждена. [Границы](operations-v34.md).

SQLite v34 backup `artifacts/backups/slimteam-v34-verified.db` создан01:58:32UTC(04:58MSK), integrityok/SHA256 `269ce5168c6bf6d15ae2d7ccee626d367512f12e49c08baea0e7c4ce575e8b35`, SHA повторно сверена. Head81d642b8f2a1;26Task/7SKU/66Audit/528WorkerCycle; supply-risk evidence0/forecasts0/sales0/price-economics0. Audit+1 противv33 — легитимный worker `sla.alerts_created`01:43UTC, не readonly-preview запись. Report `slimteam-v34-verified.db.report.json` сохранён. Не объявляется productionbackup или полный green backend.

## v0.35 — полный backend и отдельные PG/readonly proof (2026-10-06)

API0.35/head94b783d52a10 mounted/migrated, drift0/OpenAPI. Full frontend **322 passed/37 files в 05:00:38**, TS/build/lint120 files0/0/Ruffall PASS. ExtendedExport16/Quality12/Home20 componentchecks входят/пересекаются с full и не добавляются к 322. Guards проверяют explicit SKU/version selection, no/fullcatalog, finance-only optin, sourcehash409, same-valued User latepreview/binary/blob, URLsrevoke; quality frozen points/currentroles/unknown weeklyreasons.

Backend targeted **55 passed /8 skips** — пересекающийся набор; extendedruntime18+pureexport18+weeklypure23 вместе **59 passed /1 PG skip**, другой набор, не добавляется к55. **Full session93953 завершён:1843 passed /79 skipped,700.62s (11:40).** Исходный full-v34 с7fail и test-only repair сохранён выше. Зелёныйv35 — отдельный новый run, не ретроактивное переименование. Collection предшествовала44employee/32UATpure, они не входят в1843. ActualPG/restore/smoke/backup результаты ниже.

[Ограничения v35](operations-v35.md): extended5literal sheets≤500 SKU/5000 rows/5 MiB, stateless read-only RR/SQLite snapshots, без cost в SQL при выключенном финансовом optin; manual quality transactionpoint notlatestcommit, system-levelconfirmed links not каждого кабинета, importdefects/currenttenantTaskrole separate, caps unknown, пропущенные недели/cohort/TZ null delta. Это не ERPexchange/companyacceptance/all22blockscompletion.

Actual PostgreSQL v35 **140 passed/3skipped121.19s**: historical8+migration35+extendedruntime. Три skips — только SQLite-dialect случаи(v32locking/v35MVCC/concurrent); actualPG RRread-only/exportMVCC/concurrentdedup выполнены. Head94→base→head с 13immutable tables PASS. Native syntheticrestore24 tables/28rejects, Decimalverified: [report](../artifacts/backups/postgres-test-3c339709c44e40caae32ec345e852010.json), dump259367 bytes SHA256 `7b311a140ad10e5c146155db90d395b06cca38dbb84fb9128b17c6c492bfabc7`. SourceDROP SQLSTATE57014/30s→sameOIDverified retry60s(try2) успешен, destinationtry1; обе UUID базы удалены. OwnedPG20784 остановлен, logs/data сохранены. Это не production/PITR/offsite/RPO.

Production qualityreadonly:7 SKU/0complete/0.0%, weeklymissingnull/no-save, [accepted screenshot](../artifacts/catalog-quality-v35-production.jpg). ExtendedST001:1product/0 links/0directBOM/1food/2 rows,include_costfalse, binarylinkprepared/noerrors. Первоначальный screenshot `catalog-extended-v35-production.jpg` остаётся историческим. После rootCSS-onlyanchor font/colorinherit новая TS/lint1220/0/build05:10 PASS;122 включает 2unmounted EmployeePickerfiles,13focusedpicker PASS отдельно. Mountedfullfrontend322/37 относится к предыдущему CSS, JS не менялся. Finalreadonly reproof05:11 [catalog-extended-v35-polished.jpg](../artifacts/catalog-extended-v35-polished.jpg) просмотрен/принят/noerrors; anchor снова подготовлен без click. CUA initial downloadwait unsupported(10s), native download event/path не подтверждены. Отдельно тем же зарегистрированным readonly runtime создан `artifacts/catalog-extended-v35-readonly.xlsx`,11684 bytes; независимо проверены 5 листы/0formulas/нет cost. Локальный созданный файл не выдаётся за browser savedpath.

Backup `artifacts/backups/slimteam-v35-verified.db` создан 02:13:58UTC(05:13MSK), integrityok/SHA256 `210f9c9ad8677588c9616862326765df5fe6a6b4029e9a797d57912e2761e393`, SHA повторно сверена. Head94,26 Task/7 SKU/66 Audit/577 WorkerCycle,qualitysnapshot0/supplyrisk0/sales0. No readonlysmoke business writes. Новые 44employee/32UATpure и 13pickerfocused — неподключённая подготовка вне full collection35; полной следующей версии не заявлено.

## v0.36 — полный новый прогон и отдельные PostgreSQL/production проверки (2026-10-06)

Head5f19a642b830/live additive migration/drift0/OpenAPI0.36. Full backend session83084 **1985 passed/89 skipped,955.55s (15:55)** завершён05:44; collection до следующих backend измененийv37. Fullfrontend **393 passed/42files16.93s**05:39:49; TS/lint129files0/0/build05:40 PASS. Первоначальные379/41 перед guards не являются финальным run.26 UAT focused tests +API-errors3 пересекаются с full, не прибавляются к393. После CSS-only spacing root новаяbuild05:42 и production reproof05:43 прошли без JSизменений; принята именно полированнаякартинка.

UAT tests охватывают manualblank5–10 сценариев/поддерживаемые mapped single-lane steps, frozen source версии/hash/tail/key, own-role подпись/finance/private redaction, unknown coverage неzero, late same-reference mutated permissions GET/POST/beforewrite и newUser callbacks, synchronous double-submit,422 editable поля/actual503+network exactretry,409 stale и bounded25 evidence; hostile source plainJSX. Сервер source/CAS/immutable и независимые writers проверены отдельно. Team/dialog/Home inert после исправления31focused PASS — пересекающийся набор, не полный browser E2E.

Actual PostgreSQL initial employee/directory/migration **92PASS/1FAIL** backing unique index representation comparison. Repair migration+UATnative **15PASS17.21s**. Финальный comprehensive **215PASS/3SKIP286.70s** historicalv25–36/employee_options/employees_page/UAT;3skips толькоSQLite-specificv32/v35. ActualPG writers prompt/map55P03 затемcommitted sourcechange newrecord409/oldreplay source_currentfalse. Не суммировать runs. Head→base→head15immutabletables. Native logical syntheticrestore26tables/32immutable rejects/Decimal: [report](../artifacts/backups/postgres-test-02961c4e5711421194f01093765e2227.json),267605bytes SHA63ceab41ee5c18e026aaf9b0572ed8fabfa2b2958efd5fd917e61eb1b7a90419; UUID source/destination dropped_verified_oid с первойпопытки. OwnedPG13908 shutdown после первого pg_ctl30s timeout во времяcheckpoint подтверждён log05:39:00/PIDgone/secondStop0, hardkillнеприменялся; logs/dataсохранены. Это не production/PITR/offsite/RPO.

Production accepted [task assignment](../artifacts/task-assignment-v36-production.jpg), [team directory](../artifacts/team-directory-v36-production.jpg), [polished UAT](../artifacts/process-uat-v36-polished.jpg). Initialprocess-uat-v36-production.jpg исторический. NEW seed_uat_ui_fixture.py/production-fixture-smoke.mjs использовали исключительноcopied `.tools/ui-fixtures/slimteam-v36-ui.db`:synthetic1map1plan5cases1not_checked4missing; browserreadonly безPOST/autofacts. Live0maps0plans0UAT evidence. Helperprod20564stopped/dev3000restoredAPI7604worker17416/session23257. Это форма и фикстура, не проверенная компанией бизнес-процедура.

Backup `artifacts/backups/slimteam-v36-verified.db`02:43:53UTC integrityok/head5f19a642b830/SHA256 `2b82b8f26958513e54b7221e5e6afe5151571f80ea014940cadda0ab13d6d724` повторносверена;26tasks7SKU66audit685worker cycles/0maps,liveUATempty. Coverage107/107readonly/Ruff/heuristicscan0findings; heuristic не доказывает отсутствие всех секретов. [Границы](operations-v36.md). Следующие изменения вне collection не считаются проверенными этим full.
