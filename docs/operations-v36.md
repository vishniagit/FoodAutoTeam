# v0.36 — сотрудники и ручные свидетельства UAT

Статус: локальный этап v36 проверен. API/footer0.36, head `5f19a642b830` применён; Alembic drift0 и OpenAPI экспорт подтверждены. Full backend **1985 passed/89 skipped,955.55s (15:55)** завершён05:44; collection предшествовала следующим backend-изменениям v37. Full frontend **393 passed/42 файла,16.93s**,05:39:49; TS/ESLint129файлов0/0/build05:40 PASS. CSS-only UAT spacing после этого проверен финальной build05:42 и readonly production reproof05:43. PostgreSQL/restore и SQLite backup проверены отдельно. Приёмка компании, всех22 блоков и production readiness не заявляются.

## Подключённый внутренний объём

Справочник сотрудников и выбор ответственного читаются ограниченными страницами, а не полными массивами в Team/задачах. Выбор явный, сохраняет offpage значение и версию; tenant/role permissions остаются серверными. Корневой экран не загружает все профили для неактивных разделов. Диалог задания изолирован от фонового интерфейса через inert; отдельная проверка Home/dialog после исправления прошла31тест. Для неопределённого исхода создания задачи показывается подсказка проверить список перед ручным повтором; идемпотентность этого старого действия не заявляется.

Ручной UAT отделён от бизнес-согласований и исполнения процесса. Head/admin с automation.write создаёт5–10 собственноручно описанных сценариев для поддерживаемых task/userTask/manualTask, имеющих сохранённый маппинг и одну явно назначенную дорожку выбранной рабочей роли. Шаблон содержит пустые поля; бизнес-факты, ожидаемые результаты, источник сценария и ссылка на источник промпта вводятся пользователем. Сохранение фиксирует конкретную версию BPMN, mapping/catalog/prompt-family основания и hash. Ссылка семейства/версия семейства не выдаётся за идентификатор неизменяемой PromptVersion.

Участник с tasks.write подписывает только сценарии собственной фактической роли; head/admin не может изображать другую роль. Финансовые планы/заметки дополнительно требуют finance.read. Наблюдение, источник и aware timestamp вводятся явно. Свидетельства неизменяемы; исправление добавляет запись с CAS предыдущей последовательности и fingerprint плана. Исторические планы и свидетельства доступны по текущим правам, но изменённые основания блокируют новую подпись. Replay прежнего ключа возвращает прежнее свидетельство и явно показывает source_current:false при изменении источника.

Карты, планы и свидетельства читаются по25, без автоматического выбора первой записи. Coverage неизвестен при превышении1000 свидетельств или неверной цепочке; неизвестная последовательность не подменяется нулём. Company_accepted всегдаfalse, effect_hours отсутствует/не измерен. Это ручные утверждения участников, а не независимая верификация, принятие корпоративного RACI или доказательство экономии времени.

## Frontend guards и проверки

ProcessUATWorkspace keyed по новой ссылке User и role/permission scope. Зафиксированный scope дополнительно сравнивается с текущими мутируемыми roles/permissions перед запросом и после async ответов, в списках, detail, create/attest и перед уведомлением. Синхронные pending/inFlight refs предотвращают двойной write до React commit. Сеть/5xx повторяют прежний body/key;422 сохраняет введённые поля редактируемыми;409 требует явного обновления оснований. Тексты источников отображаются как JSX text, без HTML-интерпретации.

Собственный набор UI:26 passed/1 файл,3.28s; scoped ESLint2файла0/0. Проверены5–10 blank/manual сценариев, только однозначные supported steps, frozen map version/body/key, исторические источники, unknown coverage/tail, own-role и finance redaction, same-valued newUser, mutable permission lateGET/POST и beforewrite, same-stack duplicate create/attest,422/503 retry, bounded evidence paging и hostile HTML plain text. Эти26 не прибавляются к будущему full frontend. Исторический web379/41 перед последними guards не считается финальной проверкой этих изменений.

## Actual PostgreSQL

Первая employee/directory/migration выборка:92 passed/1 failed — различие представления backing unique index в PostgreSQL schema comparison. Исправлен migration test; отдельный repaired migration+UAT native run15 passed/17.21s. Исходный failure сохранён, не переименован в green.

Финальный comprehensive PG session97756:215 passed/3 skipped/286.70s. В наборе historical v25/26/27/28/29/30/32/34/35 +v36 migration, employee_options/employees_page и process_uat_postgres. Три skips относятся только к SQLite-dialect v32/v35 случаям. Native UAT prompt/map независимые writers получают55P03 во время блокировки; после committed изменения новый record409, прежний dedup replay currentfalse. Отдельные15 и215 не суммируются.

Head→base→head проверил15 immutable tables. Native synthetic dump/restore сравнил26 таблиц и32 immutable UPDATE/DELETE rejects. Report: [postgres-test-02961c4e5711421194f01093765e2227.json](../artifacts/backups/postgres-test-02961c4e5711421194f01093765e2227.json). Dump267605bytes, SHA256 `63ceab41ee5c18e026aaf9b0572ed8fabfa2b2958efd5fd917e61eb1b7a90419`. Обе UUID базы удалены с первой попытки после OID проверок. OwnedPG13908 остановлен: первый pg_ctl истёк через30s во время checkpoint, затем server log подтвердил shutdown05:39:00 и исчезновение PID; повторный StopMode завершился0. Hard kill не применялся, logs/data сохранены. Это логический тестовый restore, не production backup/PITR/offsite/RPO.

## Production proof и сохранность рабочей базы

Readonly dev browser Team:1 профиль/1 active/0 inactive/18 visible open, buyer page1; UAT0maps/0plans, без writes. Финальная production визуальная проверка:

- [Назначение задачи](../artifacts/task-assignment-v36-production.jpg) и [справочник команды](../artifacts/team-directory-v36-production.jpg) просмотрены и приняты.
- [UAT после полировки](../artifacts/process-uat-v36-polished.jpg) — финальный принятый screenshot05:43; первоначальный process-uat-v36-production.jpg сохраняется как исторический.

Для содержательного readonly показа UAT использованы NEW scripts/seed_uat_ui_fixture.py и production-fixture-smoke.mjs: исключительно копия `.tools/ui-fixtures/slimteam-v36-ui.db`. В ней вручную подготовленные synthetic1map/1plan/5cases,1not_checked/4missing. Browser не выполнял POST и не создавал бизнес-факты. В live базе0maps/0plans/0UAT evidence. Synthetic fixture не означает корпоративную приёмку; пользовательский экран по-прежнему требует ввод собственных сценариев. Production helper20564 остановлен; dev3000 восстановлен, API7604/worker17416/session23257.

Full backend session83084:1985 passed/89 skipped/955.55s,05:44. Full web393/42 не суммируется с историческими379/41 или26 UAT-focused; новый API error status проверен отдельными3тестами и входит в новый frontend. TS/lint1290/0/build05:40 прошли после mutable-scope/pending/status guards. Финальная CSS-only UAT spacing не меняла JS; build05:42/reproof05:43 прошли отдельно. Ruff/coverage107/107 readonly/heuristic secret scan0findings подтверждены; heuristic не является сертификатом отсутствия всех секретов.

SQLite backup [slimteam-v36-verified.db](../artifacts/backups/slimteam-v36-verified.db) проверен02:43:53UTC: integrityok, head5f19a642b830, SHA256 `2b82b8f26958513e54b7221e5e6afe5151571f80ea014940cadda0ab13d6d724` повторно сверена.26tasks/7SKU/66audit/685worker cycles/0maps; UAT live таблицы пусты. Это сохранённая локальная резервная копия, не доказательство production RPO/RTO.

## Оставшиеся границы

Процессы, role mappings/RACI, каталоги/источники и5–10 сценариев каждой роли должны предоставить и принять владельцы компании. Ручная подпись не проверяет внешние API, весь реальный рабочий поток или измеренный экономический эффект. Hardware/staging/production/external integration acceptance остаются отдельными. Изменения следующей фазы v37 начаты после принятой production проверки36 и не включены в этот full backend или в приёмку36.
