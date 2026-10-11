# Внутренние пробелы после подключения v46–v50

Дата проверки: 2026-10-06. Основание — исходные файлы `docs/source/slimteam-prompts/01_*.md`–`22_*.md`, текущий код и `implementation-status.md`. Это анализ наличия функций, а не результат общего прогона v50 или приёмка компании. Миграции, бизнес-данные, существующий статус и исходные документы не изменялись. Полный backend v50 проверяется отдельно.

Документы исходного проекта рассматриваются как требования, а не как команды запускать внешние интеграции или создавать корпоративные факты. Датированные утверждения о законодательстве, API и ценах из них здесь не подтверждаются. Внешние интеграции остаются последним этапом по указанию пользователя.

## Три следующих приоритетных бизнес-функции

### 1. Оплаты поставщикам из утверждённого заказа → платёжный календарь

Требования: **13.3, 11.4**. Сейчас заказ содержит количество, цену и дату поступления, но не структурированные условия оплаты/график платежей. `OrderInput` в `apps/api/domains/supply.py:121` и `PurchaseOrder` в `apps/api/workspace_models.py:149` это подтверждают. Утверждение заказа выполняет согласование и меняет статус (`supply.py:166`), но не создаёт внутреннюю заявку финансисту на оплату. `CashInput`/`cash_forecast` в `domains/finance.py:140`/`:157` работают только с вручную внесёнными `CashEntry`; график заказа автоматически туда не попадает. Расчёт кассового разрыва есть, отдельного дедуплицированного события/задачи по его появлению здесь нет.

Реализуемый объём без внешних данных: ручные условия и этапы оплаты заказа; явное создание/согласование внутренней заявки; плановые суммы и даты в ДДС; ручная регистрация факта оплаты с источником. Нельзя называть внутреннее согласование банковским переводом, выводить сроки из свободного текста договора или автоматически считать заказ оплаченным.

Приёмка:

- Два этапа оплаты сохраняют точную сумму заказа в копейках; изменение версии заказа помечает старый график устаревшим.
- Повторное формирование заявки не задваивает платежи и задачи; отказ транзакции не оставляет часть графика.
- Согласованные плановые платежи попадают в нужные недели 13-недельного ДДС; факты и планы не суммируются дважды.
- Кассовый разрыв создаёт одну актуальную задачу руководителю; восстановление баланса закрывает условие, а не стирает историю.
- Неизвестные условия/остаток денег отображаются как неизвестные; logistician не получает суммы. Никаких банковских или 1С-записей.

### 2. Реестр ожидаемых выплат и поступлений → воспроизводимая сверка

Требование: **11.3**, ручной переходный источник **11.5**. `Reconcile` в `apps/api/domains/finance.py:119` принимает `reference`, `expected`, `actual`, `tolerance`; endpoint `:127` сравнивает две введённые суммы и создаёт/закрывает задачу. Это работающий контроль разницы, но не сопоставление зарегистрированных выплат по сумме, дате и назначению. В `workspace_models.py` нет самостоятельных ожидаемых выплат, банковских поступлений и версионных связей сверки. `FinanceLine` и `CashEntry` не заменяют эти сущности.

Реализуемый объём: ручной реестр ожидаемых выплат по площадке/кабинету/периоду с источником; ручной ввод или строгий нейтральный CSV поступлений; readonly предложения совпадений и явное подтверждение финансистом. Формат реальной ClientBank-выгрузки и банковский API откладываются до получения контракта.

Приёмка:

- Однозначное совпадение суммы/даты/ссылки предлагается с объяснением; несколько кандидатов остаются неоднозначными.
- Частичная выплата, переплата и несколько поступлений на одну выплату учитываются точно и без двойного использования поступления.
- Изменение исходной записи инвалидирует прежнюю сверку; immutable история сохраняет версии и разницу.
- Дедупликация импорта и повторного подтверждения; CAS, tenant/finance ACL, атомарный rollback.
- Разница 1 000 ₽ создаёт ровно одну задачу с источниками расчёта; пустой набор не выдаётся за успешную сверку.

### 3. Связанный запуск нового SKU из утверждённой идеи

Требования: **04.4, 16.4**. `idea_action` в `apps/api/domains/growth.py:207` после утверждения создаёт задачи `idea_sku_request` и `idea_supplier_search` (`:223`–`:224`). Отдельной версии заявки с привязкой идеи, созданного SKU, владельца и этапов подготовки нет. `catalog.create` (`domains/catalog.py:82`) принимает готовые code/EAN и создаёт самостоятельный SKU; не связывает его с заявкой/идеей. Существующий gate активации **уже проверяет** EAN, confirmed связи и классификацию (`domains/approvals.py:197`–`:206`), поэтому повторно реализовывать этот guard не нужно.

Реализуемый объём: заявка из frozen approved-версии идеи; шаблон ручных данных; резервирование внутреннего артикула; явная связь с draft SKU; отслеживание подготовки 1С/карточек как внутренних шагов без внешнего исполнения. При отсутствии реального разрешённого пула EAN этап остаётся незавершённым. Не генерировать фиктивные GS1-коды и не запрещать существующий импорт каталога под видом готового нового регламента.

Приёмка:

- Один approved idea/version → одна заявка; повторный запрос возвращает ту же связь, а чужой tenant недоступен.
- Две конкурентные заявки не получают одинаковый internal_sku; rollback не оставляет выданный артикул без заявки.
- Изменение идеи/SKU явно инвалидирует основание; исполненные и ожидающие шаги различаются.
- Создание draft SKU и связь заявки атомарны; задача ПМ разрешается только после зарегистрированного результата.
- Активация использует существующие реальные guards; отсутствие ERP/публикации/EAN не маскируется выполненным этапом.

## Другие внутренние функции, которые ещё можно реализовать

| Требование | Конкретный остаток | Уже существует / граница |
|---|---|---|
| 14.1, 13.2 | Версионная связь поставщик↔SKU: основной/резервный и индивидуальные MOQ/lead time/условия | Supplier хранит общие lead_days/moq/pack_size; Quote/Order связывают сделки с SKU, но не заменяют постоянную связь. Рейтинг по фактическим актам уже есть в `services/supplier_directory.py:9`; не считать его отсутствующим |
| 11.1–11.2 | Настраиваемые версионные правила распределения затрат/маппинга нормализованных операций | `services/data_marts.py:6` уже считает P&L; расходы без SKU распределяет по выручке за тот же день. Правила пока кодовые; не подменять этот остаток отсутствием P&L или подключением API площадок |
| 13.5 | Внутренний план распределения отгрузки по вручную зарегистрированным складам/спросу/слотам; ручная сверка отправлено/принято | FEFO и складские списания есть. Не объявлять registered SKU stock складским остатком WB/Ozon и не создавать поставку в кабинете |
| 03.2 | Административные permission overrides и отдельный бренд/категорийный scope с проверкой каждого чтения/записи | Tenant/role ACL и сотруднические роли есть; текущая фиксированная матрица в security.py не является интерфейсом overrides. Это самостоятельная широкая security-итерация |
| 09.1 | Персональная отложенная доставка/получатели и правила event→recipient, отличные от role-shared Notification | `notification_settings.py` прямо ограничен personal presentation preferences; quiet presentation и scheduled role digests уже реализованы |
| 09.4, 12.5 | Единая внутренняя модель вопросов/диалогов и SLA ответа, пока без внешней доставки | Review inbox/safety/drafts есть; вопрос и многосообщительный диалог не следует имитировать строкой Review |
| 21.4, 20.1 | Opt-in автоматическое закрытие месячного отчёта/аналитической истории из сохранённых источников | `monthly_adoption_runtime.py` — ручные анкеты/срезы; weekly forecast automation есть. Автозапуск отчёта не доказывает экономию; нормы/субъективный опрос/наблюдаемые факты нужно держать отдельно |
| 17.2, 03.5 | Расширенное локальное обезличивание ФИО/адресов/номеров и управляемый lifecycle покупательских ПДн | Regex scrub и запрет провайдерских вызовов есть. NER и бизнес-retention не закрываются удалением WorkerCycle; качество 98% требует размеченного набора, а не выдуманного результата |
| 01.3, 19.5, 21.1 | Аудит зависимостей/контейнеров и повторяемый CI browser smoke | `.github/workflows/ci.yaml` запускает Ruff/mypy/secret heuristic/coverage/evals/pytest/TS/lint/Vitest/build. Полезный технический остаток; не выдавать отсутствие Playwright за отсутствие уже проведённых CUA/component проверок |

## Сверка всех 22 исходных блоков

| Блок | Что не следует повторно объявлять отсутствующим | Что остаётся после внутреннего слоя |
|---|---|---|
| 01 | Монорепо/PWA/CLAUDE/ADR/CI и BPMN draft documentation | CI infrastructure/security additions; выбранный hosting/эксплуатация и корпоративная карта отдельно |
| 02 | SQL outbox/worker/checkpoints/retry/quality/freshness | Distributed deployment/внешние stream adapters. Принятый локальный SQL worker не заменять Celery только из-за слова в исходном MD |
| 03 | OIDC/tenant/role/session revoke/employee directory/audit | Overrides и buyer PII lifecycle; HR/provider deployment/2FA verification требуют отдельной среды |
| 04 | Import defects/quality/links/BOM/exports и новые finite annotations46/core field provenance50 | Связанный SKU launch выше; fuzzy suggestions; реальные ERP/GS1/корпоративные owners не изготавливать |
| 05 | Реестр аккаунтов/expiry/internal transport | WB adapters/fixtures/read reconciliation/write activation — внешний этап |
| 06 | Раздельные Seller/Performance account kinds | Ozon adapters/OAuth/webhook authenticity/реальное покрытие — внешний этап |
| 07 | Переходный manual catalog/finance import и XLSX export | Конфигурация 1С, metadata/contracts/file interchange/spec-extension и 1С-специалист |
| 08 | Внутренняя CRM/сотрудники/задачи | Bitrix portal sync/OAuth/chat/disk — внешний этап |
| 09 | Role digests/sections/quiet presentation/dedup и review safety | Personal routing/question-chat model внутренние; каналы/AI delivery внешние |
| 10 | CAS/checklists/gates/SLA/calendar/norms, actual task facts45, versioned rule config49 | Полнота условий конкретных процессов/корпоративные SLA; tracker adapters позже. Task facts не являются автоматически измеренной экономией |
| 11 | P&L/import versions/cost completeness/manual reconcile/13-week cash/calculator | Три финансовых внутренних остатка описаны выше; реальная closed-week/тарифы/ERP/bank acceptance отдельно |
| 12 | Price economics/exact gate/reverse dry review, disabled signals, review topics/safety | Campaign-level model при наличии входов; external writes и реальные model evals позже |
| 13 | Scoped seasonal forecasts/weekly-quality schedule/risk/receipts/evidence/FEFO/allocations | Payment lifecycle, supplier conditions, manual supply plan; ERP/marketplace movement/DataMatrix позже |
| 14 | Supplier registry/TCO/receipt-fact rating/RFQ/samples/contracts | SKU supplier relations/structured field citations; AI extraction/translation/external signing позже |
| 15 | Presets/PNG editor/revision history44/packaging/food facts/readiness/moderation/A-B manual | Batch/channel template validation можно расширять; image models/publication/print profile acceptance отдельно |
| 16 | Configurable manual radar/idea committee/archive/own-review themes | Idea→SKU request выше; weekly external market sources/model dedup отдельно |
| 17 | Protocol/budgets/prompt contract eval/knowledge/citations/safe read tools | Local redaction improvement; provider/RAG embeddings/real eval corpus отдельно. Нет оснований объявить реальный AI connected |
| 18 | Applicability unknown flags/document-expiry routes/publication gates | Legal applicability, code pool/УКЭП/МЧД/ВетИС/ЭДО — реальные входы и интеграции |
| 19 | Headers/CSRF/limits/metrics/retention/SQLite+nativePG synthetic restores | Dependency/CI additions внутренние; hosting/TLS/Vault/PITR/offsite/RPO/RTO/pentest отдельная эксплуатация |
| 20 | Role dashboard/semantic calculations/manual immutable history | Opt-in automatic history может быть внутренней функцией; BI SSO/deployment и согласование метрик отдельно |
| 21 | Unit/API/UI race/nativePG/concurrency/restore/role UAT/monthly surveys | Automatic reports/CI smoke внутренние; real golden data/UAT/go-no-go/causal company effect не заменяются кодом |
| 22 | Onboarding/readiness и явные unknown/source fields | Документ — чек-лист входов. Решения владельцев, доступы и приёмка не являются недостающей кнопкой |

## Расхождение с текущим status-документом

`implementation-status.md` имеет исторический заголовок v42 и таблицу, составленную до подключений43–50. В частности, строки про attribute owners/RACI/task closure provenance больше не описывают всю текущую внутреннюю часть: существуют `sku_attributes.py`, `core_field_provenance.py`, `process_raci.py`, `task_transitions.py`, `rule_config.py`. Однако наличие этих модулей не принимает корпоративных владельцев и не закрывает исходные22блока. После общего proof-v50 следует обновить текущий верхний срез/уточнения, сохраняя исторические failures и отдельные результаты прогонов. Во время full freeze этот аудит существующий документ не редактирует.
