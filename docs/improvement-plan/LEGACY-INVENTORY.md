# Реестр 86 старых инструментов

[Общий план](README.md) · [Задача FIX-029](fixes/FIX-029-legacy-tools.md) · [Современные экраны](SCREEN-INVENTORY.md)

Источник: `apps/web/components/Workspace.tsx`, массив `pages`. Найдено **86 записей**. Это отдельный реестр инструментов, а не ещё 86 независимых современных страниц: часть функций уже встроена или объединена.

Столбец «Основной вход» фиксирует принятый маршрут. Все 86 оригинальных полных инструментов дополнительно доступны через `/tools/<tool>`; каталог инструментов учитывает права. Приёмка FIX-029 и финальный обход зафиксированы в [протоколе](../interface-acceptance.md).

Решения и сохранённые операции указаны построчно. Ни один исходный инструмент не удалён только из-за похожего названия; действующие входы и права проверены.


## Главная и общая навигация

[Главная и общая навигация](blocks/01-home-and-navigation.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Личная очередь уведомлений | `/legacy/personal-delivery` | `/tools/personal-delivery` | Встроен в общую оболочку; сохранены исходные операции |
| Мой день | `/legacy/overview` | `/` | Объединить: основной раздел; служебные операции `/tools/overview` |
| Уведомления | `/legacy/notifications` | `/settings/notifications?notifications=open` | Объединить: основной раздел; служебные операции `/tools/notifications` |
| Дайджесты команды | `/legacy/team-digests` | `/tools/team-digests` | Встроен в общую оболочку; сохранены исходные операции |

## Задачи и календарь

[Задачи и календарь](blocks/02-tasks-and-calendar.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Командная работа | `/legacy/tasks` | `/tasks` | Объединить: основной раздел; служебные операции `/tools/tasks` |
| Шаблоны задач | `/legacy/task-types` | `/tasks/templates` | Объединить: основной раздел; служебные операции `/tools/task-types` |
| Согласования | `/legacy/approvals` | `/tasks/approvals` | Объединить: основной раздел; служебные операции `/tools/approvals` |
| Рабочий календарь | `/legacy/calendar` | `/settings/calendar` | Объединить: основной раздел; служебные операции `/tools/calendar` |
| История переходов задач | `/legacy/task-transitions` | `/tools/task-transitions` | Встроен в общую оболочку; сохранены исходные операции |

## Товары и данные товара

[Товары и данные товара](blocks/03-catalog-and-product-data.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Сопоставление товаров WB / Ozon | `/legacy/marketplace-offers` | `/products/quality` | Объединить: основной раздел; служебные операции `/tools/marketplace-offers` |
| Каталог товаров | `/legacy/catalog` | `/products` | Объединить: основной раздел; служебные операции `/tools/catalog` |
| Матрица SKU · XLSX | `/legacy/sku-matrix` | `/tools/sku-matrix` | Встроен в общую оболочку; сохранены исходные операции |
| Дефекты импорта | `/legacy/import-defects` | `/tools/import-defects` | Встроен в общую оболочку; сохранены исходные операции |
| Сроки документов | `/legacy/quality-expiry` | `/tools/quality-expiry` | Встроен в общую оболочку; сохранены исходные операции |
| Характеристики товара | `/legacy/food-specs` | `/products/specs` | Объединить: основной раздел; служебные операции `/tools/food-specs` |
| Операционные атрибуты товара | `/legacy/sku-attributes` | `/products/attributes` | Объединить: основной раздел; служебные операции `/tools/sku-attributes` |
| Источники полей карточки | `/legacy/core-field-provenance` | `/tools/core-field-provenance` | Встроен в общую оболочку; сохранены исходные операции |
| Документы качества | `/legacy/compliance` | `/tools/compliance` | Встроен в общую оболочку; сохранены исходные операции |
| Качество данных | `/legacy/quality` | `/tools/quality` | Встроен в общую оболочку; сохранены исходные операции |
| История качества справочника | `/legacy/catalog-quality` | `/tools/catalog-quality` | Встроен в общую оболочку; сохранены исходные операции |
| Расширенная выгрузка · XLSX | `/legacy/catalog-extended-export` | `/tools/catalog-extended-export` | Встроен в общую оболочку; сохранены исходные операции |

## Новые продукты, контент и дизайн

[Новые продукты, контент и дизайн](blocks/04-new-products-and-creative.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Запуск товара из идеи | `/legacy/sku-launch` | `/tools/sku-launch` | Встроен в общую оболочку; сохранены исходные операции |
| Образцы товаров | `/legacy/samples` | `/products/samples` | Объединить: основной раздел; служебные операции `/tools/samples` |
| Сравнение карточек | `/legacy/content-experiments` | `/tools/content-experiments` | Встроен в общую оболочку; сохранены исходные операции |
| Макеты упаковки | `/legacy/packaging` | `/tools/packaging` | Встроен в общую оболочку; сохранены исходные операции |
| Качество карточек | `/legacy/content-quality` | `/tools/content-quality` | Встроен в общую оболочку; сохранены исходные операции |
| Новые продукты · ИИ-упаковка | `/legacy/new-products` | `/products/design` | Объединить: основной раздел; служебные операции `/tools/new-products` |
| Студия дизайнера | `/legacy/designer` | `/products/designer` | Объединить: основной раздел; служебные операции `/tools/designer` |
| Контент | `/legacy/content` | `/products/content` | Объединить: основной раздел; служебные операции `/tools/content` |
| Идеи | `/legacy/ideas` | `/products/ideas` | Объединить: основной раздел; служебные операции `/tools/ideas` |
| Радар идей | `/legacy/radar` | `/tools/radar` | Встроен в общую оболочку; сохранены исходные операции |

## Продажи, цены и покупатели

[Продажи, цены и покупатели](blocks/05-sales-and-customers.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Отчёт WB / Ozon | `/legacy/marketplace-sales` | `/sales/report` | Объединить: основной раздел; служебные операции `/tools/marketplace-sales` |
| Вопросы и диалоги покупателей | `/legacy/buyer-conversations` | `/tools/buyer-conversations` | Встроен в общую оболочку; сохранены исходные операции |
| Экономика цены | `/legacy/price-economics` | `/tools/price-economics` | Встроен в общую оболочку; сохранены исходные операции |
| Цена и реклама DRY | `/legacy/change-reviews` | `/tools/change-reviews` | Встроен в общую оболочку; сохранены исходные операции |
| Темы отзывов | `/legacy/review-analysis` | `/tools/review-analysis` | Встроен в общую оболочку; сохранены исходные операции |
| Аналитические срезы | `/legacy/data-marts` | `/tools/data-marts` | Встроен в общую оболочку; сохранены исходные операции |
| Сигналы продаж | `/legacy/sales-signals` | `/sales/signals` | Объединить: основной раздел; служебные операции `/tools/sales-signals` |
| Продажи | `/legacy/sales` | `/tools/sales` | Встроен в общую оболочку; сохранены исходные операции |
| CRM | `/legacy/crm` | `/sales/clients` | Объединить: основной раздел; служебные операции `/tools/crm` |
| Покупатели | `/legacy/reviews` | `/sales/reviews` | Объединить: основной раздел; служебные операции `/tools/reviews` |

## Закупки и склад

[Закупки и склад](blocks/06-supply-and-warehouse.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Остатки по складам | `/legacy/marketplace-stocks` | `/supply/stock` | Объединить: основной раздел; служебные операции `/tools/marketplace-stocks` |
| Планы отгрузок и приёмка | `/legacy/shipment-plans` | `/supply/shipments` | Объединить: основной раздел; служебные операции `/tools/shipment-plans` |
| Условия поставщиков по SKU | `/legacy/supplier-sku-conditions` | `/tools/supplier-sku-conditions` | Встроен в общую оболочку; сохранены исходные операции |
| Запросы КП | `/legacy/rfqs` | `/supply/rfq` | Объединить: основной раздел; служебные операции `/tools/rfqs` |
| Поставщики | `/legacy/suppliers` | `/supply/suppliers` | Объединить: основной раздел; служебные операции `/tools/suppliers` |
| Договоры поставщиков | `/legacy/contracts` | `/supply/contracts` | Объединить: основной раздел; служебные операции `/tools/contracts` |
| Закупки и приёмка | `/legacy/procurement` | `/supply/orders` | Объединить: основной раздел; служебные операции `/tools/procurement` |
| Риск задержки поставки | `/legacy/supply-risk` | `/tools/supply-risk` | Встроен в общую оболочку; сохранены исходные операции |
| Списание партий | `/legacy/disposal` | `/tools/disposal` | Встроен в общую оболочку; сохранены исходные операции |
| Карантин партий | `/legacy/quarantine` | `/tools/quarantine` | Встроен в общую оболочку; сохранены исходные операции |
| Решения по прогнозам | `/legacy/forecast-decisions` | `/tools/forecast-decisions` | Встроен в общую оболочку; сохранены исходные операции |
| Качество прогноза | `/legacy/forecast-quality` | `/tools/forecast-quality` | Встроен в общую оболочку; сохранены исходные операции |
| Расписание проверки прогноза | `/legacy/forecast-automation` | `/tools/forecast-automation` | Встроен в общую оболочку; сохранены исходные операции |
| Планирование закупок | `/legacy/planning` | `/supply` | Объединить: основной раздел; служебные операции `/tools/planning` |

## Финансы и себестоимость

[Финансы и себестоимость](blocks/07-finance-and-costs.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Управленческая прибыль | `/legacy/management-profit` | `/finance` | Объединить: основной раздел; служебные операции `/tools/management-profit` |
| Маппинг финансовых статей | `/legacy/finance-mapping` | `/tools/finance-mapping` | Встроен в общую оболочку; сохранены исходные операции |
| Планы оплаты заказов | `/legacy/order-payments` | `/tools/order-payments` | Встроен в общую оболочку; сохранены исходные операции |
| Сверка выплат и поступлений | `/legacy/payout-reconciliation` | `/finance/payouts/register` | Объединить: основной раздел; служебные операции `/tools/payout-reconciliation` |
| Финансы | `/legacy/finance` | `/tools/finance` | Встроен в общую оболочку; сохранены исходные операции |
| Себестоимость партий | `/legacy/lot-costs` | `/finance/lot-costs` | Объединить: основной раздел; служебные операции `/tools/lot-costs` |
| Распределение затрат | `/legacy/lot-allocations` | `/tools/lot-allocations` | Встроен в общую оболочку; сохранены исходные операции |

## Команда и процессы

[Команда и процессы](blocks/08-team-and-processes.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Автоматические отчёты | `/legacy/automatic-capture` | `/tools/automatic-capture` | Встроен в общую оболочку; сохранены исходные операции |
| Карты процессов | `/legacy/process-maps` | `/team/processes` | Объединить: основной раздел; служебные операции `/tools/process-maps` |
| Ролевые проверки процессов | `/legacy/process-uat` | `/tools/process-uat` | Встроен в общую оболочку; сохранены исходные операции |
| Команда | `/legacy/team` | `/team/people` | Объединить: основной раздел; служебные операции `/tools/team` |
| Нагрузка и сроки | `/legacy/workload` | `/team/workload` | Объединить: основной раздел; служебные операции `/tools/workload` |
| Замеры трудозатрат | `/legacy/effort` | `/tools/effort` | Встроен в общую оболочку; сохранены исходные операции |
| Месячное внедрение | `/legacy/monthly-adoption` | `/tools/monthly-adoption` | Встроен в общую оболочку; сохранены исходные операции |
| База знаний | `/legacy/knowledge` | `/tools/knowledge` | Встроен в общую оболочку; сохранены исходные операции |

## Настройки и система

[Настройки и система](blocks/09-settings-and-system.md)

| Старый инструмент | Прямой адрес | Основной вход | Решение |
|---|---|---|---|
| Источники маркетплейсов | `/legacy/marketplace-sources` | `/tools/marketplace-sources` | Встроен в общую оболочку; сохранены исходные операции |
| Хранение персональных данных | `/legacy/pii-lifecycle` | `/tools/pii-lifecycle` | Встроен в общую оболочку; сохранены исходные операции |
| Политики доступа | `/legacy/access-policies` | `/settings/access` | Объединить: основной раздел; служебные операции `/tools/access-policies` |
| Настройки уведомлений | `/legacy/notification-settings` | `/settings/notifications` | Объединить: основной раздел; служебные операции `/tools/notification-settings` |
| Автоматизация | `/legacy/automation` | `/tools/automation` | Встроен в общую оболочку; сохранены исходные операции |
| Диагностика API | `/legacy/request-metrics` | `/tools/request-metrics` | Встроен в общую оболочку; сохранены исходные операции |
| Очередь и worker | `/legacy/queue-health` | `/tools/queue-health` | Встроен в общую оболочку; сохранены исходные операции |
| Хранение истории | `/legacy/retention` | `/tools/retention` | Встроен в общую оболочку; сохранены исходные операции |
| Инструменты помощника | `/legacy/assistant-tools` | `/tools/assistant-tools` | Встроен в общую оболочку; сохранены исходные операции |
| Бюджеты AI | `/legacy/ai-gateway` | `/tools/ai-gateway` | Встроен в общую оболочку; сохранены исходные операции |
| Промпты и проверки | `/legacy/prompts` | `/tools/prompts` | Встроен в общую оболочку; сохранены исходные операции |
| Готовность организации | `/legacy/onboarding` | `/tools/onboarding` | Встроен в общую оболочку; сохранены исходные операции |
| Активные сессии | `/legacy/sessions` | `/settings/sessions` | Объединить: основной раздел; служебные операции `/tools/sessions` |
| Потоки данных | `/legacy/streams` | `/tools/streams` | Встроен в общую оболочку; сохранены исходные операции |
| Интеграции | `/legacy/integrations` | `/settings/integrations` | Объединить: основной раздел; служебные операции `/tools/integrations` |
| Журнал действий | `/legacy/audit` | `/settings/audit` | Объединить: основной раздел; служебные операции `/tools/audit` |
