# Результат внедрения единого дизайна

Дата: 15.10.2026. Концепция и этапы: [11-unified-design-system.md](11-unified-design-system.md).

## Что внедрено

Единые токены палитры, локальный Noto Sans, тёмная навигация, светлые поверхности, стандарты кнопок, полей, фокуса, статусов, таблиц, карточек, диалогов и мобильных размеров. В 69 CSS-файлах 610 повторяющихся цветовых значений заменены семантическими токенами. Цвета площадок и содержательных графиков сохраняют своё значение. Новый стандарт распространяется и на старый Workspace.

## Проверки и границы

- Инвентаризация: 91 файловый маршрут, включая 14 динамических шаблонов.
- Production: 175 адресов (89 основных и объектных + 86 старых экранов), каждый на 1440 и 390 px: 350 представлений.
- Дополнительно: 13 выбранных адресов на 820 и 320 px: 26 представлений.
- Ошибок выполнения JavaScript, сбоев навигации и горизонтального переполнения документа в этих обходах не обнаружено.
- 24 представления старых экранов повторно проверены после штатного ограничения частоты API. Временные ошибки запросов не повторились.
- 12 production-сценариев: общий дизайн и контраст, инструменты страницы, задачи (редактирование и права чтения), ИИ-студия, компьютер и телефон.
- 1328 веб-тестов прошли; TypeScript, lint и production build прошли. Отдельно прошли 4 теста API остатков WB.

Это проверка рендеринга всех перечисленных страниц и выбранных взаимодействий, а не всех возможных бизнес-операций, ролей и состояний данных. Широкие таблицы и доски имеют внутреннюю прокрутку. Проверки не изменяли рабочие задачи и товары; платная генерация изображений не запускалась.

Сохраняется реальная ошибка источника маркетплейса: ключ отклонён или не имеет права чтения отчёта. Экран `/legacy/marketplace-sources` проверен в состоянии ошибки; заполненное состояние требует действующего доступа. Ошибка оформления и ошибка внешнего источника не смешиваются.

## Файловые маршруты

Динамические страницы проверены на существующих объектах. В отчёте оставлены шаблоны без идентификаторов и названий рабочих объектов. Страница входа дополнительно проверена общим браузерным сценарием.

| Шаблон | Результат 1440 / 390 px |
|---|---|
| `/login` | Пройдено: вход и общий дизайн |
| `/finance/cashflow` | Пройдено |
| `/finance/expenses` | Пройдено |
| `/finance/lot-costs` | Пройдено |
| `/finance` | Пройдено |
| `/finance/payouts` | Пройдено |
| `/finance/payouts/register` | Пройдено |
| `/finance/unit` | Пройдено |
| `/` | Пройдено |
| `/products/[sku]/channels` | Пройдено |
| `/products/[sku]/content` | Пройдено |
| `/products/[sku]/data` | Пройдено |
| `/products/[sku]/documents` | Пройдено |
| `/products/[sku]/economics` | Пройдено |
| `/products/[sku]/history` | Пройдено |
| `/products/[sku]` | Пройдено |
| `/products/[sku]/sales` | Пройдено |
| `/products/[sku]/stock` | Пройдено |
| `/products/[sku]/supply` | Пройдено |
| `/products/attributes` | Пройдено |
| `/products/cards` | Пройдено |
| `/products/content` | Пройдено |
| `/products/costs` | Пройдено |
| `/products/design` | Пройдено |
| `/products/designer` | Пройдено |
| `/products/documents` | Пройдено |
| `/products/fill` | Пройдено |
| `/products/ideas` | Пройдено |
| `/products/import` | Пройдено |
| `/products/new` | Пройдено |
| `/products` | Пройдено |
| `/products/quality` | Пройдено |
| `/products/readiness` | Пройдено |
| `/products/samples` | Пройдено |
| `/products/specs` | Пройдено |
| `/sales/abc` | Пройдено |
| `/sales/ads` | Пройдено |
| `/sales/clients` | Пройдено |
| `/sales/funnel` | Пройдено |
| `/sales/geo` | Пройдено |
| `/sales/month` | Пройдено |
| `/sales` | Пройдено |
| `/sales/price-effect` | Пройдено |
| `/sales/prices/index` | Пройдено |
| `/sales/prices` | Пройдено |
| `/sales/prices/preview` | Пройдено |
| `/sales/prices/promos` | Пройдено |
| `/sales/report` | Пройдено |
| `/sales/reviews/drafts` | Пройдено |
| `/sales/reviews/insights` | Пройдено |
| `/sales/reviews` | Пройдено |
| `/sales/reviews/questions` | Пройдено |
| `/sales/reviews/templates` | Пройдено |
| `/sales/signals` | Пройдено |
| `/settings/access` | Пройдено |
| `/settings/audit` | Пройдено |
| `/settings/automation` | Пройдено |
| `/settings/calendar` | Пройдено |
| `/settings/integrations` | Пройдено |
| `/settings/launch` | Пройдено |
| `/settings/notifications` | Пройдено |
| `/settings` | Пройдено |
| `/settings/sessions` | Пройдено |
| `/settings/system` | Пройдено |
| `/supply/contracts` | Пройдено |
| `/supply/lots` | Пройдено |
| `/supply/orders/[id]` | Пройдено |
| `/supply/orders` | Пройдено |
| `/supply/ozon` | Пройдено |
| `/supply` | Пройдено |
| `/supply/rfq` | Пройдено |
| `/supply/shipments` | Пройдено |
| `/supply/sourcing` | Пройдено |
| `/supply/stock` | Пройдено |
| `/supply/stuck` | Пройдено |
| `/supply/suppliers/[id]` | Пройдено |
| `/supply/suppliers` | Пройдено |
| `/supply/wb` | Пройдено |
| `/tasks/[id]` | Пройдено |
| `/tasks/approvals` | Пройдено |
| `/tasks` | Пройдено |
| `/tasks/recurring` | Пройдено |
| `/tasks/templates` | Пройдено |
| `/team/knowledge` | Пройдено |
| `/team` | Пройдено |
| `/team/people` | Пройдено |
| `/team/processes` | Пройдено |
| `/team/time` | Пройдено |
| `/team/workload` | Пройдено |
| `/legacy/[[...screen]]` | 86 экранов; см. ниже |
| `/reports/marketplaces` | Пройдено |

## Сохранённые рабочие экраны

| Экран | Результат 1440 / 390 px |
|---|---|
| `/legacy/access-policies` | Пройдено |
| `/legacy/ai-gateway` | Пройдено |
| `/legacy/approvals` | Пройдено |
| `/legacy/assistant-tools` | Пройдено |
| `/legacy/audit` | Пройдено |
| `/legacy/automatic-capture` | Пройдено |
| `/legacy/automation` | Пройдено |
| `/legacy/buyer-conversations` | Пройдено |
| `/legacy/calendar` | Пройдено |
| `/legacy/catalog` | Пройдено |
| `/legacy/catalog-extended-export` | Пройдено |
| `/legacy/catalog-quality` | Пройдено |
| `/legacy/change-reviews` | Пройдено |
| `/legacy/compliance` | Пройдено |
| `/legacy/content` | Пройдено |
| `/legacy/content-experiments` | Пройдено |
| `/legacy/content-quality` | Пройдено |
| `/legacy/contracts` | Пройдено |
| `/legacy/core-field-provenance` | Пройдено |
| `/legacy/crm` | Пройдено |
| `/legacy/data-marts` | Пройдено |
| `/legacy/designer` | Пройдено |
| `/legacy/disposal` | Пройдено |
| `/legacy/effort` | Пройдено |
| `/legacy/finance` | Пройдено |
| `/legacy/finance-mapping` | Пройдено |
| `/legacy/food-specs` | Пройдено |
| `/legacy/forecast-automation` | Пройдено |
| `/legacy/forecast-decisions` | Пройдено |
| `/legacy/forecast-quality` | Пройдено |
| `/legacy/ideas` | Пройдено |
| `/legacy/import-defects` | Пройдено |
| `/legacy/integrations` | Пройдено |
| `/legacy/knowledge` | Пройдено |
| `/legacy/lot-allocations` | Пройдено |
| `/legacy/lot-costs` | Пройдено |
| `/legacy/management-profit` | Пройдено |
| `/legacy/marketplace-offers` | Пройдено |
| `/legacy/marketplace-sales` | Пройдено |
| `/legacy/marketplace-sources` | Оформление проверено; ошибка данных |
| `/legacy/marketplace-stocks` | Пройдено |
| `/legacy/monthly-adoption` | Пройдено |
| `/legacy/new-products` | Пройдено |
| `/legacy/notification-settings` | Пройдено |
| `/legacy/notifications` | Пройдено |
| `/legacy/onboarding` | Пройдено |
| `/legacy/order-payments` | Пройдено |
| `/legacy/overview` | Пройдено |
| `/legacy/packaging` | Пройдено |
| `/legacy/payout-reconciliation` | Пройдено |
| `/legacy/personal-delivery` | Пройдено |
| `/legacy/pii-lifecycle` | Пройдено |
| `/legacy/planning` | Пройдено |
| `/legacy/price-economics` | Пройдено |
| `/legacy/process-maps` | Пройдено |
| `/legacy/process-uat` | Пройдено |
| `/legacy/procurement` | Пройдено |
| `/legacy/prompts` | Пройдено |
| `/legacy/quality` | Пройдено |
| `/legacy/quality-expiry` | Пройдено |
| `/legacy/quarantine` | Пройдено |
| `/legacy/queue-health` | Пройдено |
| `/legacy/radar` | Пройдено |
| `/legacy/request-metrics` | Пройдено |
| `/legacy/retention` | Пройдено |
| `/legacy/review-analysis` | Пройдено |
| `/legacy/reviews` | Пройдено |
| `/legacy/rfqs` | Пройдено |
| `/legacy/sales` | Пройдено |
| `/legacy/sales-signals` | Пройдено |
| `/legacy/samples` | Пройдено |
| `/legacy/sessions` | Пройдено |
| `/legacy/shipment-plans` | Пройдено |
| `/legacy/sku-attributes` | Пройдено |
| `/legacy/sku-launch` | Пройдено |
| `/legacy/sku-matrix` | Пройдено |
| `/legacy/streams` | Пройдено |
| `/legacy/supplier-sku-conditions` | Пройдено |
| `/legacy/suppliers` | Пройдено |
| `/legacy/supply-risk` | Пройдено |
| `/legacy/task-transitions` | Пройдено |
| `/legacy/task-types` | Пройдено |
| `/legacy/tasks` | Пройдено |
| `/legacy/team` | Пройдено |
| `/legacy/team-digests` | Пройдено |
| `/legacy/workload` | Пройдено |

## Публикация

Production-сборка `yh0qpYqSpy9AKoIGxP0qa`. Публичный HTTPS проверен после переключения: 5 основных экранов на 1440/390 px, реальный вход, общий шрифт и палитра, без ошибок выполнения и переполнения. Предыдущий релиз и детали публикации записаны в `deploy/slimteam-demo/README.md`. Снимки и исходные машинные отчёты находятся в игнорируемом `.tools/design-system-audit/`; они не включены в репозиторий, поскольку содержат рабочие данные.
