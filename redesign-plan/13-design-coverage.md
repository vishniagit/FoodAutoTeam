# Распространение единого стандарта на весь интерфейс

Дата: 15.10.2026. Продолжение [общей концепции](11-unified-design-system.md).

## Дополнительное внедрение

- 977 цветовых значений в 92 CSS-файлах перенесены на общие роли фона, поверхности, рамки, текста, выбора и статуса.
- 147 элементов в 44 TSX-файлах получили явный стандарт: ссылки, фильтры и вкладки, выбор записи, текстовые действия, иконки, сортировка.
- Фильтры и вкладки имеют одинаковую геометрию и выбранное состояние; сенсорная высота — 44 px.
- Списки базы знаний, выбор документов и другие составные элементы сохраняют структуру, получают общий фокус, состояние выбора и недоступности.
- Сохранены специальные шаблоны навигации, перехода к содержимому, предпросмотра изображения и карточек целиком. Они используют общие цвета и состояния.
- Устранён конфликт адаптивности общих иконок с кнопками меню старого Workspace; поиск в тёмной навигации оформлен согласованно.

## Область изменений

В таблице перечислены только пути исходного кода без рабочих данных. Изменения внесены дополнительно к первому проходу из отчёта 12.

| Файл | Применённый стандарт |
|---|---|
| `apps/web/app/adaptive-workspace.css` | семантическая палитра |
| `apps/web/app/analytics.css` | семантическая палитра |
| `apps/web/app/approvals-v11.css` | семантическая палитра |
| `apps/web/app/calendar.css` | семантическая палитра |
| `apps/web/app/contracts.css` | семантическая палитра |
| `apps/web/app/features.css` | семантическая палитра |
| `apps/web/app/food-specs.css` | семантическая палитра |
| `apps/web/app/globals.css` | семантическая палитра |
| `apps/web/app/material-workspace.css` | семантическая палитра |
| `apps/web/app/modern-workspace.css` | семантическая палитра |
| `apps/web/app/notification-settings.css` | семантическая палитра |
| `apps/web/app/operations.css` | семантическая палитра |
| `apps/web/app/planning.css` | семантическая палитра |
| `apps/web/app/quarantine.css` | семантическая палитра |
| `apps/web/app/samples.css` | семантическая палитра |
| `apps/web/app/task-types.css` | семантическая палитра |
| `apps/web/app/workbench.css` | семантическая палитра |
| `apps/web/app/workload.css` | семантическая палитра |
| `apps/web/components/AccessPolicyWorkspace.module.css` | семантическая палитра |
| `apps/web/components/AutomaticCaptureWorkspace.css` | семантическая палитра |
| `apps/web/components/BuyerConversationsWorkspace.css` | семантическая палитра |
| `apps/web/components/BuyerConversationsWorkspace.tsx` | общие действия и ссылки |
| `apps/web/components/CRMOverview.module.css` | семантическая палитра |
| `apps/web/components/CRMWorkspace.module.css` | семантическая палитра |
| `apps/web/components/CatalogQualityWorkspace.module.css` | семантическая палитра |
| `apps/web/components/CommerceDashboard.module.css` | семантическая палитра |
| `apps/web/components/CoreFieldProvenanceWorkspace.css` | семантическая палитра |
| `apps/web/components/DesignRevisionHistory.css` | семантическая палитра |
| `apps/web/components/DesignerStructure.module.css` | семантическая палитра |
| `apps/web/components/EffortBoundedWorkspace.css` | семантическая палитра |
| `apps/web/components/ExtendedCatalogExportWorkspace.module.css` | семантическая палитра |
| `apps/web/components/FinanceMappingWorkspace.module.css` | семантическая палитра |
| `apps/web/components/FinanceWorkspace.module.css` | семантическая палитра |
| `apps/web/components/FinanceWorkspace.tsx` | общие действия и ссылки |
| `apps/web/components/ForecastDecisionsWorkspace.module.css` | семантическая палитра |
| `apps/web/components/ForecastQualityAutomationWorkspace.css` | семантическая палитра |
| `apps/web/components/ForecastQualityWorkspace.css` | семантическая палитра |
| `apps/web/components/ForecastScopeControls.module.css` | семантическая палитра |
| `apps/web/components/GrowthBoundedWorkspaces.css` | семантическая палитра |
| `apps/web/components/MarketplaceOperationsWorkspace.css` | семантическая палитра |
| `apps/web/components/MarketplaceOperationsWorkspace.tsx` | общие действия и ссылки |
| `apps/web/components/MarketplaceSalesReport.module.css` | семантическая палитра |
| `apps/web/components/MarketplaceSalesReport.tsx` | общие действия и ссылки |
| `apps/web/components/MonthlyAdoptionWorkspace.css` | семантическая палитра |
| `apps/web/components/NavigationGroups.css` | семантическая палитра |
| `apps/web/components/NotificationCenter.tsx` | общие действия и ссылки |
| `apps/web/components/OrderPaymentsWorkspace.module.css` | семантическая палитра |
| `apps/web/components/OrderPaymentsWorkspace.tsx` | общие действия и ссылки |
| `apps/web/components/PIILifecycleWorkspace.css` | семантическая палитра |
| `apps/web/components/PackagingAIWorkspace.module.css` | семантическая палитра |
| `apps/web/components/PagedCatalogPicker.module.css` | семантическая палитра |
| `apps/web/components/PagedTasksWorkspace.tsx` | общие действия и ссылки |
| `apps/web/components/PagedTeamWorkspace.module.css` | семантическая палитра |
| `apps/web/components/PayoutReconciliationWorkspace.module.css` | семантическая палитра |
| `apps/web/components/PersonalDeliveryWorkspace.module.css` | семантическая палитра |
| `apps/web/components/PriceEconomicsWorkspace.module.css` | семантическая палитра |
| `apps/web/components/ProcessRACIWorkspace.css` | семантическая палитра |
| `apps/web/components/ProcessUATWorkspace.module.css` | семантическая палитра |
| `apps/web/components/ProcessUATWorkspace.tsx` | общие действия и ссылки |
| `apps/web/components/ProcurementWorkspace.module.css` | семантическая палитра |
| `apps/web/components/ProcurementWorkspace.tsx` | общие действия и ссылки |
| `apps/web/components/RoleDashboardWorkspace.module.css` | семантическая палитра |
| `apps/web/components/RoleDashboardWorkspace.tsx` | общие действия и ссылки |
| `apps/web/components/RuleConfigWorkspace.css` | семантическая палитра |
| `apps/web/components/SKUAttributeWorkspace.css` | семантическая палитра |
| `apps/web/components/SKULaunchWorkspace.css` | семантическая палитра |
| `apps/web/components/SalesOverview.tsx` | общие действия и ссылки |
| `apps/web/components/SalesSignalsWorkspace.module.css` | семантическая палитра |
| `apps/web/components/SeasonProfileControls.module.css` | семантическая палитра |
| `apps/web/components/ShipmentPlansWorkspace.module.css` | семантическая палитра |
| `apps/web/components/SupplierDirectoryWorkspace.module.css` | семантическая палитра |
| `apps/web/components/SupplierSKUConditionsWorkspace.module.css` | семантическая палитра |
| `apps/web/components/SupplyRiskWorkspace.module.css` | семантическая палитра |
| `apps/web/components/TaskDialogs.module.css` | семантическая палитра |
| `apps/web/components/TaskTransitionWorkspace.css` | семантическая палитра |
| `apps/web/components/TaskWorkspaceStructure.css` | семантическая палитра |
| `apps/web/components/TeamTaskMessenger.css` | семантическая палитра |
| `apps/web/components/TeamTaskMessenger.tsx` | общие действия и ссылки |
| `apps/web/components/Workspace.tsx` | общие действия и ссылки |
| `apps/web/components/WorkspaceNavigation.css` | семантическая палитра |
| `apps/web/components/WorkspaceSectionDirectory.css` | семантическая палитра |
| `apps/web/components/WorkspaceShortcuts.css` | семантическая палитра |
| `apps/web/features/finance/FinanceAnalytics.module.css` | семантическая палитра |
| `apps/web/features/finance/LotCosts.tsx` | общие действия и ссылки |
| `apps/web/features/finance/PayoutRegister.tsx` | общие действия и ссылки |
| `apps/web/features/finance/SupplierPayments.module.css` | семантическая палитра |
| `apps/web/features/finance/SupplierPayments.tsx` | общие действия и ссылки |
| `apps/web/features/products/Attributes.tsx` | общие действия и ссылки |
| `apps/web/features/products/Ideas.module.css` | семантическая палитра |
| `apps/web/features/products/Ideas.tsx` | общие действия и ссылки |
| `apps/web/features/products/Pipeline.tsx` | общие действия и ссылки |
| `apps/web/features/products/ProductSupply.tsx` | общие действия и ссылки |
| `apps/web/features/products/ProductTabs.tsx` | общие действия и ссылки |
| `apps/web/features/products/QualityDocs.tsx` | общие действия и ссылки |
| `apps/web/features/products/Readiness.module.css` | семантическая палитра |
| `apps/web/features/products/Readiness.tsx` | общие действия и ссылки |
| `apps/web/features/products/Samples.module.css` | семантическая палитра |
| `apps/web/features/products/Samples.tsx` | общие действия и ссылки |
| `apps/web/features/products/Specs.tsx` | общие действия и ссылки |
| `apps/web/features/sales/Clients.tsx` | общие действия и ссылки |
| `apps/web/features/sales/Geo.module.css` | семантическая палитра |
| `apps/web/features/sales/ReviewQueue.module.css` | семантическая палитра |
| `apps/web/features/sales/ReviewQueue.tsx` | общие действия и ссылки |
| `apps/web/features/sales/SalesReport.tsx` | общие действия и ссылки |
| `apps/web/features/settings/Audit.tsx` | общие действия и ссылки |
| `apps/web/features/settings/Calendar.module.css` | семантическая палитра |
| `apps/web/features/settings/Calendar.tsx` | общие действия и ссылки |
| `apps/web/features/settings/Sessions.tsx` | общие действия и ссылки |
| `apps/web/features/settings/System.module.css` | семантическая палитра |
| `apps/web/features/settings/System.tsx` | общие действия и ссылки |
| `apps/web/features/supply/Contracts.tsx` | общие действия и ссылки |
| `apps/web/features/supply/Lots.module.css` | семантическая палитра |
| `apps/web/features/supply/Lots.tsx` | общие действия и ссылки |
| `apps/web/features/supply/Orders.tsx` | общие действия и ссылки |
| `apps/web/features/supply/Rfq.tsx` | общие действия и ссылки |
| `apps/web/features/supply/Shipments.module.css` | семантическая палитра |
| `apps/web/features/supply/Shipments.tsx` | общие действия и ссылки |
| `apps/web/features/supply/Sourcing.tsx` | общие действия и ссылки |
| `apps/web/features/supply/Suppliers.tsx` | общие действия и ссылки |
| `apps/web/features/tasks/Tasks.module.css` | семантическая палитра |
| `apps/web/features/tasks/Tasks.tsx` | общие действия и ссылки |
| `apps/web/features/team/Knowledge.module.css` | семантическая палитра |
| `apps/web/features/team/Knowledge.tsx` | общие действия и ссылки |
| `apps/web/features/team/People.module.css` | семантическая палитра |
| `apps/web/features/team/People.tsx` | общие действия и ссылки |
| `apps/web/features/team/Processes.module.css` | семантическая палитра |
| `apps/web/features/team/Processes.tsx` | общие действия и ссылки |
| `apps/web/features/team/TeamTime.tsx` | общие действия и ссылки |
| `apps/web/features/workspace/DayTasks.module.css` | семантическая палитра |
| `apps/web/features/workspace/LegacyWorkspace.module.css` | семантическая палитра |
| `apps/web/features/workspace/Supply.module.css` | семантическая палитра |
| `apps/web/features/workspace/Team.module.css` | семантическая палитра |
| `apps/web/ui/OverviewTiles.module.css` | семантическая палитра |
| `apps/web/ui/actions.css` | семантическая палитра |
| `apps/web/ui/tokens.css` | семантическая палитра |
| `apps/web/ui/workspace.css` | семантическая палитра |

## Проверки

Повторно проверены 175 адресов на 1440 и 390 px — 350 представлений.
Ошибок JavaScript, сбоев навигации и горизонтального переполнения документа
не обнаружено. Осталась известная ошибка доступа к отчёту маркетплейса:
`/legacy/marketplace-sources` проверен в состоянии отказа ключа.


1328 веб-тестов прошли. Lint: 498 файлов, 0 ошибок и предупреждений.
Production build и проверка TypeScript прошли.
12 браузерных сценариев повторно прошли в окончательной сборке
`9B2LXA4wcc5_MtSegSAXI`. На четырёх заполненных экранах дополнительно проверены
фильтры, оформление выбранного состояния и ширина документа на 1440/390 px
(8 представлений). Для старого финансового модуля проверены скрытие мобильных
кнопок на компьютере, открытие и закрытие меню на телефоне, прозрачное поле
поиска и читаемый цвет текста тёмной навигации.

Полный повторный обход основных и старых экранов выполнялся на сборке
`PmmzYfellfIhS13XmvyFd`; после него отдельная сборка исправляет только
выявленные конфликты стилей старой навигации. Проверка затронутой навигации
и 12 сценариев проведена повторно на окончательной сборке.

Подробности публичного HTTPS и путь предыдущей сборки фиксируются в
`deploy/slimteam-demo/README.md`. Рабочие данные при проверках не изменяются.


## Публикация

Сборка `9B2LXA4wcc5_MtSegSAXI` опубликована на
https://slimteam.planner-rm.ru. После переключения 8 проверок фильтров,
выбранного состояния, навигации и мобильного меню прошли на публичном HTTPS
с реальной сессией. Предыдущая сборка сохранена в
`.tools/public-demo/release-before-20261015-complete-design/`.
