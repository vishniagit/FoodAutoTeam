# BLK — блоки платформы SlimTeam

Базовая версия кода — `533a2be8`. Ветка `platform/BLK` содержит бриф в `b9aa95f2`.

## Карта и проверки границ

Карта покрывает **2618 файлов** в `apps/api`, `apps/worker`, `apps/platform/src` и `tests`. У каждого файла один владелец из 14 рабочих блоков, `legacy` или `shared`. Маршруты, таблицы, этапы воркера, настройки, права и команды проверки описаны в карте сопровождения. [Карта сопровождения](../ARCHITECTURE.md) · [Машиночитаемая карта](../../../tools/blocks/blocks.json)

Проверки сравнивают с исходным списком уникальные пары файлов. Они падают на импорте новой внутренней зависимости и при появлении записи, у которой больше нет соответствующего импорта. Переезды строк внутри файла не требуют обновлять список. [Исходный список](../../../tools/blocks/baseline.json)

| Стек | Нарушений | Пять наиболее частых направлений |
| --- | ---: | --- |
| Python | 3024 | `work → core` (114), `sales → core` (95), `core → work` (95), `finance → core` (90), `sales → marketplaces` (83) |
| TS/TSX и CSS | 1692 | `sales → shared` (151), `core → shared` (147), `work → shared` (147), `supply → shared` (135), `content → shared` (126) |

`scripts/check-block.sh <блок>` выбирает Python-тесты блока и прямых потребителей и Vitest самого блока, затем проверяет типы всего интерфейса. Команда `--list` раскрывает выбор до запуска. [Эксплуатация](../OPERATIONS.md)

## Разделённые файлы

Количество физических строк по исходной и текущей версиям. Исключения из разбиения по брифу — сгенерированный клиент, тексты справки и данные фикстур.

| Исходный файл | Было | Строк в исходном файле после | Части после разделения |
| --- | ---: | ---: | --- |
| `apps/api/domains/workspace_v2.py` | 1311 | 55 | `workspace_v2_buying.py` (242), `workspace_v2_catalog_edit.py` (86), `workspace_v2_directory.py` (199), `workspace_v2_product_views.py` (375), `workspace_v2_readouts.py` (317), `workspace_v2_router.py` (5), `workspace_v2_work.py` (256) |
| `apps/api/services/marketplace_work.py` | 1115 | 528 | `marketplace_work_common.py` (35), `marketplace_capture.py` (412), `marketplace_work_reports.py` (181) |
| `sections/autopilot/Autopilot.tsx` | 1308 | 115 | `RuleList.tsx` (74), `RuleEditor.tsx` (391), `RuleTrial.tsx` (140), `Decisions.tsx` (368), `ActionInspector.tsx` (242) |
| `sections/editor/Editor.tsx` | 1298 | 72 | `EditorWorkspace.tsx` (85), `useEditorWorkspace.tsx` (484), `EditorActions.tsx` (120), `EditorLayers.tsx` (136), `EditorProperties.tsx` (294), `EditorOutput.tsx` (299) |
| `sections/factory/Factory.tsx` | 1259 | 197 | `FactoryWizard.tsx` (187), `useFactoryWizard.tsx` (309), `FactoryContentStep.tsx` (309), `FactoryImagesStep.tsx` (193), `FactoryPublicationSteps.tsx` (159), `FactoryPreviews.tsx` (80) |
| `sections/feedback/Feedback.tsx` | 1073 | 469 | `FeedbackFeed.tsx` (157), `FeedbackReply.tsx` (213), `FeedbackActions.tsx` (252) |
| `sections/finance/Expenses.tsx` | 1134 | 141 | `ExpenseJournal.tsx` (570), `ExpenseEditor.tsx` (160), `ExpenseRules.tsx` (187), `ExpenseSources.tsx` (107) |
| `sections/new-products/committee/AgendaItem.tsx` | 1086 | 253 | `AgendaMaterial.tsx` (259), `AgendaScoring.tsx` (222), `AgendaDecision.tsx` (362) |
| `sections/new-products/committee/Launch.tsx` | 1002 | 279 | `LaunchMilestones.tsx` (111), `LaunchBudget.tsx` (312), `LaunchExpense.tsx` (152), `LaunchReviews.tsx` (195) |
| `sections/products/Products.tsx` | 1141 | 216 | `useProductRegistry.tsx` (498), `RegistryToolbar.tsx` (295), `RegistryResults.tsx` (145), `ProductTaskDialog.tsx` (129) |
| `sections/supply/ProcurementOperations.tsx` | 1669 | 471 | `ProcurementOperationDetail.tsx` (165), `ProcurementShipments.tsx` (292), `ProcurementConditions.tsx` (432), `ProcurementRisk.tsx` (355) |
| `sections/supply/ProcurementOrders.tsx` | 1438 | 350 | `ProcurementOrderComposer.tsx` (399), `ProcurementOrderActions.tsx` (142), `ProcurementOrderDetail.tsx` (318), `ProcurementReceiptEvidence.tsx` (259) |
| `sections/supply/Supply.tsx` | 1174 | 211 | `SupplyView.tsx` (350), `useSupplyView.tsx` (526), `Warehouse.tsx` (197) |
| `sections/tables/TableScreen.tsx` | 1574 | 56 | `TableContent.tsx` (231), `useTableContent.tsx` (541), `TableToolbar.tsx` (95), `TableAiTools.tsx` (269), `TableFilters.tsx` (245), `TableData.tsx` (247), `TableHistory.tsx` (87), `TableSettings.tsx` (123) |
| `sections/tasks/Tasks.tsx` | 1187 | 254 | `useTasksScreen.tsx` (521), `TasksToolbar.tsx` (280), `TaskToolsPanel.tsx` (122), `TaskViews.tsx` (223) |
| `shell/LiveApp.tsx` | 1397 | 157 | `WorkspaceRoutes.ts` (56), `WorkspaceShell.tsx` (384), `WorkspaceSidebar.tsx` (272), `WorkspaceSections.tsx` (196), `useWorkspaceShell.tsx` (296), `CreateTask.tsx` (185) |
| `styles.css` | 4581 | 11 | `controls-and-cards.css` (559), `data-composition.css` (478), `foundation.css` (451), `interaction-and-motion.css` (583), `overlays-and-responsive-layout.css` (516), `product-and-operation-layout.css` (519), `readout-and-mobile-layout.css` (472), `registry-density.css` (401), `selection-and-labels.css` (152), `tables-and-data.css` (451) |
| `ui/Chart.tsx` | 1217 | 376 | `useChartView.tsx` (479), `ChartSettingsSheet.tsx` (300), `ChartActions.tsx` (200) |
| `ui/data.tsx` | 1095 | 114 | `BaseDataTable.tsx` (353), `useDataTable.tsx` (533), `RegistryCards.tsx` (94), `Kanban.tsx` (53), `VirtualTaskList.tsx` (52), `table-cells.tsx` (18) |
| `ui/primitives.tsx` | 1319 | 108 | `form-fields.tsx` (356), `indicators.tsx` (174), `cards.tsx` (167), `metrics.tsx` (343), `layout-controls.tsx` (216) |
| `tests/test_marketplace_work.py` | 1095 | 514 | `test_marketplace_capture.py` (485), `test_marketplace_content.py` (123) |

Сохранены точки входа экранов и импортов Python. `workspace_v2.py` регистрирует части в исходной последовательности. Имена двух конфликтующих компонентов OpenAPI закреплены в перенесённых DTO. CSS подключается с прежним порядком правил.

## Мёртвый код

Удалённые файлы и объявления проверены по импортам, вызовам, тестам, инструментам и исходникам `apps/web`.

- `apps/platform/src/ui/details-menu.ts` — `fitDetailsMenu` и файл целиком.
- `apps/platform/src/ui/AiProgress.tsx` — `AiSpinner`.
- `apps/platform/src/shell/Screens.tsx` — `Home`.
- `apps/api/services/approval_gates.py` — `validate_route`.
- `apps/api/services/cash_ledger.py` — `label_rule_key`.
- `apps/api/services/cash_ledger.py` — `save_label_rule`.
- `apps/api/services/cash_ledger.py` — `accrual_by_category`.
- `apps/api/services/marketplace_reports.py` — `start_job`.
- `apps/api/services/money_v2.py` — `wb_money`.
- `apps/api/services/telegram_report.py` — `month_so_far`.

Единственный оставшийся TypeScript-файл без входящего импорта в анализе — `main.tsx`. Его загружает `index.html`. Модули Python в обоих каталогах либо достижимы из приложения, либо имеют статические ссылки из тестов или инструментов, либо обслуживают зарегистрированные маршруты. Старые маршруты сохранены для решения владельца.

<details>
<summary>Кандидаты для проверки экспортов TypeScript</summary>

У этих экспортов статический анализ приложения и тестов не нашёл внешнего читателя. Список включает объявления, используемые внутри файла, и части интерфейсов модулей. Они требуют проверки контрактов вспомогательных скриптов и возможных динамических обращений перед удалением.

- `experience/ScreenLayout.tsx` — `naturalHeight`.
- `experience/block-catalog.ts` — `blockFamily`, `BlockFamily`, `metricCatalog`.
- `experience/blocks.ts` — `layoutPage`.
- `help/article.ts` — `faqText`, `ArticleSection`, `Faq`, `TopicExtra`, `readOnly`, `salesRights`, `financeRights`, `catalogRights`, `taskRights`, `teamRights`.
- `help/content.ts` — `Guide`.
- `i18n/ru.ts` — `messages`, `MessageKey`.
- `lab/shared.tsx` — `MarketRow`, `tone`.
- `lib/report-draft.ts` — `ReportDraft`.
- `sections/ai-data/job.tsx` — `pending`.
- `sections/ai-data/model.ts` — `Draft`.
- `sections/ai/anomaly-model.ts` — `AnomalyItem`, `AnomalyAttention`.
- `sections/ai/draft.ts` — `Request`.
- `sections/automation/data.ts` — `TypeCatalog`, `FieldsCatalog`, `FieldValues`.
- `sections/automation/model.ts` — `Trigger`.
- `sections/autopilot/BidRule.tsx` — `BidForm`.
- `sections/autopilot/model.ts` — `Trial`.
- `sections/editor/model.ts` — `photoLayer`, `History`.
- `sections/editor/photo-image.ts` — `EditorMessage`.
- `sections/factory/model.ts` — `Category`, `Dirty`.
- `sections/finance/PnlArticles.tsx` — `MonthEditor`.
- `sections/finance/advanced-shared.tsx` — `advancedRoot`.
- `sections/finance/navigation.ts` — `FinanceNavigation`.
- `sections/finance/x7-model.ts` — `Suggestion`.
- `sections/imports/model.ts` — `Field`.
- `sections/insights/model.ts` — `View`.
- `sections/marketing/model.ts` — `weekStart`.
- `sections/new-products/MarketResearch.tsx` — `MarketReportView`.
- `sections/new-products/PackagingGallery.tsx` — `packagingImage`.
- `sections/new-products/SupplierResearchSamples.tsx` — `samplesKey`.
- `sections/new-products/SupplierSelection.tsx` — `Details`.
- `sections/new-products/committee/Committee.tsx` — `Roster`.
- `sections/new-products/committee/Launch.tsx` — `Launch`.
- `sections/new-products/committee/model.ts` — `Outcome`.
- `sections/new-products/market-model.ts` — `MarketQuota`, `CostLine`.
- `sections/new-products/model.ts` — `group`.
- `sections/new-products/research-model.ts` — `ResearchFilters`.
- `sections/new-products/supplier-offer-model.ts` — `QuoteInput`, `Letter`, `formatUnits`.
- `sections/new-products/unit-calculator-model.ts` — `percentKeys`, `numericKeys`.
- `sections/products/ProductPulse.tsx` — `pulseMetrics`.
- `sections/products/audit-model.ts` — `AuditProvider`.
- `sections/products/catalog-model.ts` — `Choice`.
- `sections/products/model.ts` — `ProductPrefs`.
- `sections/products/shared.tsx` — `unallocatedOnly`.
- `sections/products/status-model.ts` — `OffStatus`.
- `sections/reports/ReportResult.tsx` — `Value`.
- `sections/reports/marketplace-analytics-model.ts` — `Cell`.
- `sections/sales/model.ts` — `hasValues`, `Overview`, `Breakdown`, `defaults`.
- `sections/settings/LifecycleReasons.tsx` — `reasonKey`.
- `sections/settings/OnecStock.tsx` — `onecKey`.
- `sections/settings/SiteAccess.tsx` — `keyTypes`.
- `sections/settings/Synchronizations.tsx` — `syncKey`.
- `sections/settings/roles-model.ts` — `Area`.
- `sections/supply/model.ts` — `permissions`.
- `sections/tables/TemplateGallery.tsx` — `markFresh`.
- `sections/tables/adaptive.ts` — `minWidth`, `defaultLayout`.
- `sections/tasks/TaskCollaboration.tsx` — `seriesBody`.
- `sections/tasks/model.ts` — `TaskPage`.
- `sections/tasks/quick-parser.ts` — `Product`, `Token`.
- `shell/assistant-model.ts` — `Conversation`.
- `shell/events.ts` — `tableNotice`.
- `shell/jobs-model.ts` — `JobQueue`.
- `ui/AiProgress.tsx` — `useElapsed`, `activePhase`.
- `ui/Attention.tsx` — `attentionTone`.
- `ui/BlockMenu-model.ts` — `BlockContext`.
- `ui/CustomFields.tsx` — `useCustomizationOwner`.
- `ui/DragDrop.tsx` — `DragTask`.
- `ui/OverflowMenu.tsx` — `OverflowAction`.
- `ui/RequestState.tsx` — `isRequestCancellation`.
- `ui/SectionTabs.tsx` — `SectionTab`.
- `ui/SidePanel.tsx` — `usePhone`.
- `ui/TableRows.tsx` — `cellValue`.
- `ui/WorkbookExport.tsx` — `workbookMime`, `WorkbookFile`, `BinaryFile`.
- `ui/chart-layout.ts` — `isComposition`.
- `ui/layout-controls.tsx` — `AddButton`.
- `ui/primitives.tsx` — `buttonVariants`.
- `ui/table-preferences.ts` — `RegistryTableState`.
- `ui/useShortcuts.tsx` — `ShortcutHelp`, `sectionShortcuts`.

</details>

## Старое приложение

Статическая инвентаризация выделила 58 старых роутеров и 19 сервисов, доступных по путям `apps/web` и без выявленной зависимости новой платформы. Это около 8,3 тыс. строк, которые можно рассматривать для отдельного отключения. Совместимые учётные записи, помощник, уведомления, общие DTO, команды финансов и сервисы, используемые новой витриной, остаются частью рабочего контура. [Инвентаризация](../ARCHITECTURE.md#старое-приложение)

## Проверки и ограничения приёмки

| Проверка | Результат |
| --- | --- |
| Границы блоков | Python и фронтенд прошли сравнение с базой парами файлов. |
| `scripts/check-block.sh help` | 34 Python-теста, 19 Vitest-тестов и typecheck прошли. |
| OpenAPI | Полная схема совпала побайтово с исходной после сохранения порядка роутеров и имён DTO. SHA-256 `f36aae75aa2d0411f0e3b9e24ce8a955a9049837295fffafb7c6efb9af3e586b`. |
| PostgreSQL 18 и Alembic | Миграция на отдельной временной базе и `alembic check` прошли. `No new upgrade operations detected`. |
| Сборка и стили | Финальная сборка Vite прошла с полным typecheck. Все 46 CSS-ассетов совпали с исходной сборкой по SHA-256. |
| Lint | ESLint и проверка токенов прошли. Ruff изменённых Python-модулей прошёл. Общая проверка Ruff зарегистрировала прежний F821 в `committee_schemas.py`. |
| Покрытие справки | `help:coverage --strict` — 100%, 301 из 301 сценария. |
| Прицельный pytest | 209 сценариев проверены. В итоговом прицельном прогоне 200 прошли, девять прерваны таймаутом подготовки. Девять сценариев и четыре проверки границ прошли при повторе после восстановления хоста. |
| Полный pytest | 541 файл, 23 партии. 16 350 тестов прошли, 44 пропущены, ошибок 0. Партии выполнялись максимум двумя процессами с отдельными кластерами PostgreSQL. |
| Полный Vitest | 179 файлов, 957 тестов прошли в повторном последовательном прогоне. Сценарий календаря прошёл отдельно и в полном прогоне. |
| Визуальный обход | Все доступные вкладки и группы учебной фикстуры прошли `sweep.sh` с проверками `legacy,content,axe`. По 1 068 состояний на исходной и новой сборках, head и manager, 1440 и 390 px, светлая и тёмная темы. Дефектов 0 на обеих. Матрицы проверок совпали после нормализации идентификаторов фикстур. Первый обход с полным набором детекторов остановлен после 211 состояний исходной сборки и зафиксировал 43 срабатывания, в том числе на мобильных вкладках задач и фулфилмента. |

Первый однопроцессный прогон pytest был прерван при 5 ГиБ доступной памяти и заполненном swap. После восстановления хоста полный повтор выполнен партиями с очисткой временных данных. Кластеры PostgreSQL работали только через отдельные Unix-сокеты. Для визуальной проверки использован локальный учебный набор. Стенд не обращался к внешним сервисам.

## Вопросы владельцу

1. Есть ли внешние клиенты для совместимых маршрутов v2, CRM/опта и старых интеграционных витрин из списка в архитектуре? Это определяет, какие роутеры можно снять с монтирования отдельным выпуском.
2. Какой учебный набор данных использовать для приёмки дополнительных визуальных детекторов? На исходной локальной фикстуре они дали 43 срабатывания в первых 211 состояниях. Для набора `legacy,content,axe` ноль дефектов подтверждён на обеих сборках.

Временные стенды и кластеры остановлены. Временные файлы BLK удалены.
