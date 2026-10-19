# Реестр всех современных экранов

[Общий план](README.md) · [Старые инструменты](LEGACY-INVENTORY.md)

На 18.10.2026 найдено **99 шаблонов** в `apps/web/app/(workspace)`: **85 статических и 14 динамических**. Динамический `[sku]`/`[id]` проверяется на нескольких реальных либо тестовых сущностях; это не конечный перечень всех товаров/задач.

Каждый шаблон отнесён к одному блоку и хотя бы одной предметной карточке. Совпадение файла маршрута с опубликованным релизом проверено для всех 99 шаблонов. Все маршруты также приняты в итоговом браузерном проходе: обычные экраны и динамические сущности проверены отдельно. Подробности и границы — в [протоколе](../interface-acceptance.md). Статус каждого экрана ведётся в карте его блока.

Для каждой строки дополнительно применяются критерии из [ACCEPTANCE.md](ACCEPTANCE.md).

## Главная и общая навигация

[Главная и общая навигация](blocks/01-home-and-navigation.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/` | [Маршрут](../../apps/web/app/(workspace)/page.tsx) · [MyDay](../../apps/web/features/workspace/MyDay.tsx) | Главные действия соответствуют роли; переход из показателя открывает нужные задачи/данные, Magic Plus и уведомления доступны. | [FIX-005](fixes/FIX-005-shell-navigation.md) |

## Задачи и календарь

[Задачи и календарь](blocks/02-tasks-and-calendar.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/tasks/[id]` | [Маршрут](../../apps/web/app/(workspace)/tasks/[id]/page.tsx) · [Tasks](../../apps/web/features/tasks/Tasks.tsx) | Открывается точная задача; статус, сроки, исполнитель, обсуждение, версия и возврат в очередь согласованы. | [FIX-006](fixes/FIX-006-tasks-kanban.md) |
| `/tasks/approvals` | [Маршрут](../../apps/web/app/(workspace)/tasks/approvals/page.tsx) · [Approvals](../../apps/web/features/tasks/Approvals.tsx) | Решение относится к точному документу/версии; отказ требует объяснения, повтор не создаёт второе решение. | [FIX-006](fixes/FIX-006-tasks-kanban.md) |
| `/tasks/calendar` | [Маршрут](../../apps/web/app/(workspace)/tasks/calendar/page.tsx) · [TaskCalendar](../../apps/web/features/tasks/TaskCalendar.tsx) | Сегодня/неделя/месяц и смена срока используют согласованный часовой пояс; есть задачи без срока и доступ к карточке. | [FIX-007](fixes/FIX-007-calendar-recurring.md) |
| `/tasks` | [Маршрут](../../apps/web/app/(workspace)/tasks/page.tsx) · [Tasks](../../apps/web/features/tasks/Tasks.tsx) | Личные/командные задачи, фильтры, канбан и возврат из карточки сохраняют состояние; перенос имеет подтверждённый результат. | [FIX-006](fixes/FIX-006-tasks-kanban.md) |
| `/tasks/recurring` | [Маршрут](../../apps/web/app/(workspace)/tasks/recurring/page.tsx) · [Recurring](../../apps/web/features/tasks/Recurring.tsx) | Правило и ближайший запуск понятны; выбор товара не ограничен первой порцией, изменения формы защищены. | [FIX-007](fixes/FIX-007-calendar-recurring.md), [FIX-009](fixes/FIX-009-bounded-pickers.md) |
| `/tasks/templates` | [Маршрут](../../apps/web/app/(workspace)/tasks/templates/page.tsx) · [Templates](../../apps/web/features/tasks/Templates.tsx) | До явного запуска выбран товар/исполнитель и понятен результат; повтор не создаёт лишний набор задач. | [FIX-007](fixes/FIX-007-calendar-recurring.md), [FIX-009](fixes/FIX-009-bounded-pickers.md) |

## Товары и данные товара

[Товары и данные товара](blocks/03-catalog-and-product-data.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/products/[sku]/channels` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/channels/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Внешний товар, кабинет, коэффициент упаковки и статус связи относятся к выбранному SKU. | [FIX-008](fixes/FIX-008-catalog-product-context.md) |
| `/products/[sku]/content` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/content/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Площадка и материалы этого SKU различимы; переход в редактирование/дизайн не меняет товар. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-016](fixes/FIX-016-content-materials.md) |
| `/products/[sku]/data` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/data/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Факты карточки, пищевая информация, особенности и их источники согласованы; пустые поля ведут к редактору своего SKU. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-010](fixes/FIX-010-food-information.md), [FIX-011](fixes/FIX-011-product-attributes.md) |
| `/products/[sku]/documents` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/documents/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Открываются документы именно этого товара; точный doc/revision и возврат в каталог сохраняются. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-012](fixes/FIX-012-quality-documents.md) |
| `/products/[sku]/economics` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/economics/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Цена, затраты и прибыль имеют понятные источники; переходы сохраняют SKU и финансовые права. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-023](fixes/FIX-023-finance-metrics.md) |
| `/products/[sku]/history` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/history/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx), [ProductChanges](../../apps/web/features/products/ProductChanges.tsx) | Показаны события выбранного SKU, инициатор/дата/версия и доступные подробности без изменения данных. | [FIX-008](fixes/FIX-008-catalog-product-context.md) |
| `/products/[sku]` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Название, фото, показатели и следующие действия относятся к точному SKU; каталог возврата сохранён. | [FIX-008](fixes/FIX-008-catalog-product-context.md) |
| `/products/[sku]/sales` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/sales/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Период/площадка и строки продаж относятся к выбранному товару; отсутствие источника явно обозначено. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/products/[sku]/stock` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/stock/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Остатки площадок и своего склада различимы; партии и карантин не подменяются общей цифрой. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-020](fixes/FIX-020-stock-and-planning.md), [FIX-022](fixes/FIX-022-lots-and-cost-flow.md) |
| `/products/[sku]/supply` | [Маршрут](../../apps/web/app/(workspace)/products/[sku]/supply/page.tsx) · [ProductCard](../../apps/web/features/products/ProductCard.tsx) | Заказы, поставщики и условия относятся к выбранному SKU; точные связи с документами сохранены. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/products/attributes` | [Маршрут](../../apps/web/app/(workspace)/products/attributes/page.tsx) · [Attributes](../../apps/web/features/products/Attributes.tsx) | Поля сгруппированы по назначению и владельцу; устаревшее значение, подтверждение и изменение различимы. | [FIX-011](fixes/FIX-011-product-attributes.md) |
| `/products/costs` | [Маршрут](../../apps/web/app/(workspace)/products/costs/page.tsx) · [Costs](../../apps/web/features/products/Costs.tsx) | Стоимость товара отделена от партии; источник/дата/полнота расчёта видны, финансовые права соблюдены. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-023](fixes/FIX-023-finance-metrics.md) |
| `/products/documents` | [Маршрут](../../apps/web/app/(workspace)/products/documents/page.tsx) · [QualityDocs](../../apps/web/features/products/QualityDocs.tsx) | Файл, сроки, SKU и ревизия связаны; ошибка политики напоминаний видна, загрузка/правки защищены. | [FIX-012](fixes/FIX-012-quality-documents.md) |
| `/products/fill` | [Маршрут](../../apps/web/app/(workspace)/products/fill/page.tsx) · [Fill](../../apps/web/features/products/Fill.tsx) | Видно незаполненное поле, источник, доступную роль и результат сохранения; готовность обновляется. | [FIX-008](fixes/FIX-008-catalog-product-context.md), [FIX-013](fixes/FIX-013-excel-and-matching.md) |
| `/products/import` | [Маршрут](../../apps/web/app/(workspace)/products/import/page.tsx) · [Import](../../apps/web/features/products/Import.tsx) | Файл → сопоставление → предпросмотр → применение → построчный итог; частичный результат и повтор объяснены. | [FIX-013](fixes/FIX-013-excel-and-matching.md) |
| `/products` | [Маршрут](../../apps/web/app/(workspace)/products/page.tsx) · [ProductRegistry](../../apps/web/features/products/ProductRegistry.tsx) | Поиск, фильтры, фото, сортировка и пагинация стабильны; возврат из карточки сохраняет список. | [FIX-008](fixes/FIX-008-catalog-product-context.md) |
| `/products/quality` | [Маршрут](../../apps/web/app/(workspace)/products/quality/page.tsx) · [Unmatched](../../apps/web/features/products/Unmatched.tsx) | Связь предложения с SKU проверяется человеком; одинаковые названия/комплекты/коды не связываются молча. | [FIX-009](fixes/FIX-009-bounded-pickers.md), [FIX-013](fixes/FIX-013-excel-and-matching.md) |
| `/products/specs` | [Маршрут](../../apps/web/app/(workspace)/products/specs/page.tsx) · [Specs](../../apps/web/features/products/Specs.tsx) | Состав/аллергены/КБЖУ/вес/хранение/источник разделены; единицы и подтверждение понятны, ввод защищён. | [FIX-010](fixes/FIX-010-food-information.md) |

## Новые продукты, контент и дизайн

[Новые продукты, контент и дизайн](blocks/04-new-products-and-creative.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/products/cards` | [Маршрут](../../apps/web/app/(workspace)/products/cards/page.tsx) · [ProductCardStudio](../../apps/web/features/products/ProductCardStudio.tsx) | Промпт/референсы → изображение карточки → история/правка; черновики и задания отделены от упаковки. | [FIX-015](fixes/FIX-015-creative-workspaces.md) |
| `/products/content` | [Маршрут](../../apps/web/app/(workspace)/products/content/page.tsx) · [ContentWorkspace](../../apps/web/features/products/ContentWorkspace.tsx) | Явное создание, материалы WB/Ozon, изображения, проверка и согласование относятся к одной версии своего SKU. | [FIX-016](fixes/FIX-016-content-materials.md) |
| `/products/design` | [Маршрут](../../apps/web/app/(workspace)/products/design/page.tsx) · [PackagingStudio](../../apps/web/features/packaging/PackagingStudio.tsx) | Упаковка по промпту и референсам; параметры, восстановление, очереди и согласование принадлежат выбранному SKU. | [FIX-015](fixes/FIX-015-creative-workspaces.md) |
| `/products/designer` | [Маршрут](../../apps/web/app/(workspace)/products/designer/page.tsx) · [Section](../../apps/web/features/workspace/Section.tsx) | Библиотека показывает сохранённый материал; проект/asset/версия и согласование не теряются при переходах. | [FIX-015](fixes/FIX-015-creative-workspaces.md) |
| `/products/editor` | [Маршрут](../../apps/web/app/(workspace)/products/editor/page.tsx) · [PhotoEditor](../../apps/web/features/photo-editor/PhotoEditor.tsx) | Исходник помещается в рабочую область; масштаб, панели, отмена, сохранение и ИИ-правка понятны. | [FIX-015](fixes/FIX-015-creative-workspaces.md) |
| `/products/ideas` | [Маршрут](../../apps/web/app/(workspace)/products/ideas/page.tsx) · [Ideas](../../apps/web/features/products/Ideas.tsx) | Поиск/сортировка/экономика и запуск идеи сохраняют версию, историю и права; уже принятую компоновку сохранить. | [FIX-014](fixes/FIX-014-samples-and-launch.md) |
| `/products/new` | [Маршрут](../../apps/web/app/(workspace)/products/new/page.tsx) · [Pipeline](../../apps/web/features/products/Pipeline.tsx) | Стадия, ответственный, причина задержки и следующий шаг каждого нового продукта понятны. | [FIX-014](fixes/FIX-014-samples-and-launch.md) |
| `/products/readiness` | [Маршрут](../../apps/web/app/(workspace)/products/readiness/page.tsx) · [Readiness](../../apps/web/features/products/Readiness.tsx) | Недостающая проверка ведёт к конкретному исправлению; пустой поиск и отсутствие доступных проверок не означают готовность. | [FIX-014](fixes/FIX-014-samples-and-launch.md) |
| `/products/samples` | [Маршрут](../../apps/web/app/(workspace)/products/samples/page.tsx) · [Samples](../../apps/web/features/products/Samples.tsx) | Запрос → отправка → получение → оценка → решение; формы защищены, оценка имеет источник и ответственного. | [FIX-014](fixes/FIX-014-samples-and-launch.md) |

## Продажи, цены и покупатели

[Продажи, цены и покупатели](blocks/05-sales-and-customers.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/sales/abc` | [Маршрут](../../apps/web/app/(workspace)/sales/abc/page.tsx) · [Abc](../../apps/web/features/sales/Abc.tsx) | Критерий ABC и итог сходятся с детализацией того же периода; нет ложной классификации при пустой базе. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales/ads` | [Маршрут](../../apps/web/app/(workspace)/sales/ads/page.tsx) · [Ads](../../apps/web/features/sales/Ads.tsx) | Расход/продажи/результат и кабинет сопоставимы; гипотеза отделена от фактического изменения рекламы. | [FIX-018](fixes/FIX-018-pricing-and-ads.md) |
| `/sales/channels` | [Маршрут](../../apps/web/app/(workspace)/sales/channels/page.tsx) · [Channels](../../apps/web/features/sales/Channels.tsx) | WB/Ozon сравниваются на одной базе, с разделением кабинетов и полноты источников. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales/clients` | [Маршрут](../../apps/web/app/(workspace)/sales/clients/page.tsx) · [Clients](../../apps/web/features/sales/Clients.tsx) | Клиент → сделка → контакт/этап → история; назначение и изменённая форма не теряются. | [FIX-019](fixes/FIX-019-customers-and-crm.md) |
| `/sales/focus` | [Маршрут](../../apps/web/app/(workspace)/sales/focus/page.tsx) · [Focus](../../apps/web/features/sales/Focus.tsx) | Недельный приоритет имеет причину и переход к соответствующим товарам/задачам. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales/funnel` | [Маршрут](../../apps/web/app/(workspace)/sales/funnel/page.tsx) · [Funnel](../../apps/web/features/sales/Funnel.tsx) | Этапы и знаменатели конверсии согласованы; неизвестная конверсия не выглядит нулевой. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales/geo` | [Маршрут](../../apps/web/app/(workspace)/sales/geo/page.tsx) · [Geo](../../apps/web/features/sales/Geo.tsx) | Регион, показатель, период и источник обозначены; клик/таблица позволяют проверить число. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales/month` | [Маршрут](../../apps/web/app/(workspace)/sales/month/page.tsx) · [Month](../../apps/web/features/sales/Month.tsx) | Факт отделён от прогноза; база, допущения, дата расчёта и недостаток данных видны. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales` | [Маршрут](../../apps/web/app/(workspace)/sales/page.tsx) · [Sales](../../apps/web/features/sales/Sales.tsx) | Сводка объясняет период, площадку, полноту источника и переход к детализации. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales/price-effect` | [Маршрут](../../apps/web/app/(workspace)/sales/price-effect/page.tsx) · [PriceEffect](../../apps/web/features/sales/PriceEffect.tsx) | До/после используют сопоставимый период и достаточную базу; «рано судить» не скрыто. | [FIX-018](fixes/FIX-018-pricing-and-ads.md) |
| `/sales/prices/index` | [Маршрут](../../apps/web/app/(workspace)/sales/prices/index/page.tsx) · [PriceIndex](../../apps/web/features/sales/PriceIndex.tsx) | Индекс Ozon имеет дату/базу сравнения и объясняет отсутствие наблюдений. | [FIX-018](fixes/FIX-018-pricing-and-ads.md) |
| `/sales/prices` | [Маршрут](../../apps/web/app/(workspace)/sales/prices/page.tsx) · [Prices](../../apps/web/features/sales/Prices.tsx) | Цена продавца, покупателя, выплата и прибыль различимы; товар и площадка переходят в расчёт. | [FIX-018](fixes/FIX-018-pricing-and-ads.md) |
| `/sales/prices/preview` | [Маршрут](../../apps/web/app/(workspace)/sales/prices/preview/page.tsx) · [PricePreview](../../apps/web/features/sales/PricePreview.tsx) | Показаны исходные коэффициенты и вариант; создание задачи не меняет цену площадки автоматически. | [FIX-018](fixes/FIX-018-pricing-and-ads.md) |
| `/sales/prices/promos` | [Маршрут](../../apps/web/app/(workspace)/sales/prices/promos/page.tsx) · [Promos](../../apps/web/features/sales/Promos.tsx) | Участие в акции, срок и цена отделены от предложения и ручной задачи. | [FIX-018](fixes/FIX-018-pricing-and-ads.md) |
| `/sales/report` | [Маршрут](../../apps/web/app/(workspace)/sales/report/page.tsx) · [SalesReport](../../apps/web/features/sales/SalesReport.tsx) | Период, обновление/экспорт, полнота источника и большие таблицы работают предсказуемо. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales/reviews/drafts` | [Маршрут](../../apps/web/app/(workspace)/sales/reviews/drafts/page.tsx) · [ReviewQueue](../../apps/web/features/sales/ReviewQueue.tsx) | Черновик сохраняет источник и версию; повтор/согласование не отправляет сообщение незаметно. | [FIX-019](fixes/FIX-019-customers-and-crm.md) |
| `/sales/reviews/insights` | [Маршрут](../../apps/web/app/(workspace)/sales/reviews/insights/page.tsx) · [ReviewInsights](../../apps/web/features/sales/ReviewInsights.tsx) | Тема/тональность/проблема ведёт к исходным обращениям того же периода/товара. | [FIX-019](fixes/FIX-019-customers-and-crm.md) |
| `/sales/reviews` | [Маршрут](../../apps/web/app/(workspace)/sales/reviews/page.tsx) · [Reviews](../../apps/web/features/sales/Reviews.tsx) | Очередь обращения и товар/кабинет понятны; фактический ответ отделён от сохранённого черновика. | [FIX-019](fixes/FIX-019-customers-and-crm.md) |
| `/sales/reviews/questions` | [Маршрут](../../apps/web/app/(workspace)/sales/reviews/questions/page.tsx) · [Questions](../../apps/web/features/sales/Questions.tsx) | Вопрос, диалог, срок и канал доставки различимы; ответ не помечается доставленным без факта. | [FIX-019](fixes/FIX-019-customers-and-crm.md) |
| `/sales/reviews/templates` | [Маршрут](../../apps/web/app/(workspace)/sales/reviews/templates/page.tsx) · [ReviewTemplates](../../apps/web/features/sales/ReviewTemplates.tsx) | Предпросмотр и редактирование шаблона показывают результат и защищают текст. | [FIX-019](fixes/FIX-019-customers-and-crm.md) |
| `/sales/signals` | [Маршрут](../../apps/web/app/(workspace)/sales/signals/page.tsx) · [SalesSignals](../../apps/web/features/sales/SalesSignals.tsx) | У сигнала понятны источник/порог/дата/ответственный и доступное действие, повтор не создаёт дубли. | [FIX-017](fixes/FIX-017-sales-analytics.md) |
| `/sales/trends` | [Маршрут](../../apps/web/app/(workspace)/sales/trends/page.tsx) · [Trends](../../apps/web/features/sales/Trends.tsx) | Оси/единицы/сравниваемые периоды и пропуски данных графика понятны. | [FIX-017](fixes/FIX-017-sales-analytics.md) |

## Закупки и склад

[Закупки и склад](blocks/06-supply-and-warehouse.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/supply/contracts` | [Маршрут](../../apps/web/app/(workspace)/supply/contracts/page.tsx) · [Contracts](../../apps/web/features/supply/Contracts.tsx) | Текст/замечания → согласование → подпись; серьёзное замечание и заблокированный поставщик учтены. | [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/supply/lots` | [Маршрут](../../apps/web/app/(workspace)/supply/lots/page.tsx) · [Lots](../../apps/web/features/supply/Lots.tsx) | Партия → срок/карантин → решение/списание → себестоимость; нужны заполненные тестовые партии. | [FIX-022](fixes/FIX-022-lots-and-cost-flow.md) |
| `/supply/orders/[id]` | [Маршрут](../../apps/web/app/(workspace)/supply/orders/[id]/page.tsx) · [Orders](../../apps/web/features/supply/Orders.tsx) | Точный заказ, версии, полученные партии/брак и связанные платежи не смешаны с другими заказами. | [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/supply/orders` | [Маршрут](../../apps/web/app/(workspace)/supply/orders/page.tsx) · [Orders](../../apps/web/features/supply/Orders.tsx) | План, согласование, отгрузка поставщиком и приёмка различимы; частичные операции и брак не теряются. | [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/supply/ozon` | [Маршрут](../../apps/web/app/(workspace)/supply/ozon/page.tsx) · [OzonPlan](../../apps/web/features/workspace/OzonPlan.tsx) | Расчёт количества и склада отделён от фактической поставки; наборы переводятся в штуки явно. | [FIX-020](fixes/FIX-020-stock-and-planning.md) |
| `/supply` | [Маршрут](../../apps/web/app/(workspace)/supply/page.tsx) · [Supply](../../apps/web/features/workspace/Supply.tsx) | Рекомендация объясняется дефицитом, сроком, кратностью и актуальными источниками по каждой площадке. | [FIX-020](fixes/FIX-020-stock-and-planning.md) |
| `/supply/rfq` | [Маршрут](../../apps/web/app/(workspace)/supply/rfq/page.tsx) · [Rfq](../../apps/web/features/supply/Rfq.tsx) | Текст, отправка, срок, ответ и КП различимы; устаревшая база не разрешает ложную повторную отправку. | [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/supply/shipments` | [Маршрут](../../apps/web/app/(workspace)/supply/shipments/page.tsx) · [Shipments](../../apps/web/features/supply/Shipments.tsx) | План/отправка/приёмка площадкой/расхождение; итоговые расхождения остаются видны, остатки не меняются от просмотра. | [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/supply/sourcing` | [Маршрут](../../apps/web/app/(workspace)/supply/sourcing/page.tsx) · [Sourcing](../../apps/web/features/supply/Sourcing.tsx) | Основной/резервный, текущие условия и причина устаревания видны; замена основного проверяет версии. | [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/supply/stock` | [Маршрут](../../apps/web/app/(workspace)/supply/stock/page.tsx) · [SupplyStock](../../apps/web/features/workspace/SupplyStock.tsx) | Свой склад и площадки не суммируются в непонятных единицах; время наблюдения и упаковка видны. | [FIX-020](fixes/FIX-020-stock-and-planning.md) |
| `/supply/stuck` | [Маршрут](../../apps/web/app/(workspace)/supply/stuck/page.tsx) · [Stuck](../../apps/web/features/supply/Stuck.tsx) | Проблемный запас Ozon имеет причину, возраст/оборачиваемость и предметный следующий шаг. | [FIX-020](fixes/FIX-020-stock-and-planning.md) |
| `/supply/suppliers/[id]` | [Маршрут](../../apps/web/app/(workspace)/supply/suppliers/[id]/page.tsx) · [Suppliers](../../apps/web/features/supply/Suppliers.tsx) | Показан точный поставщик; связанные КП/договоры/товары/заказы фильтруются по его id. | [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/supply/suppliers` | [Маршрут](../../apps/web/app/(workspace)/supply/suppliers/page.tsx) · [Suppliers](../../apps/web/features/supply/Suppliers.tsx) | Контакты, статус, условия и КП; блокировка/архив не скрывают историю, поиск и переходы понятны. | [FIX-021](fixes/FIX-021-procurement-and-suppliers.md) |
| `/supply/turnover` | [Маршрут](../../apps/web/app/(workspace)/supply/turnover/page.tsx) · [Turnover](../../apps/web/features/supply/Turnover.tsx) | Формула и горизонт оборачиваемости понятны; отсутствие продаж не даёт ложной оценки. | [FIX-020](fixes/FIX-020-stock-and-planning.md) |
| `/supply/warehouse` | [Маршрут](../../apps/web/app/(workspace)/supply/warehouse/page.tsx) · [WarehouseStock](../../apps/web/features/workspace/WarehouseStock.tsx) | Источник 1С, дата и остаток SKU сопоставлены; отсутствие загрузки ведёт к настройке/файлу. | [FIX-020](fixes/FIX-020-stock-and-planning.md) |
| `/supply/wb` | [Маршрут](../../apps/web/app/(workspace)/supply/wb/page.tsx) · [WbStock](../../apps/web/features/supply/WbStock.tsx) | Склады WB, единицы и дефицит относятся к выбранному источнику; неполная база обозначена. | [FIX-020](fixes/FIX-020-stock-and-planning.md) |

## Финансы и себестоимость

[Финансы и себестоимость](blocks/07-finance-and-costs.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/finance/cashflow` | [Маршрут](../../apps/web/app/(workspace)/finance/cashflow/page.tsx) · [SupplierPayments](../../apps/web/features/finance/SupplierPayments.tsx) | План платежа, подтверждение, факт и остаток обязательств согласованы с заказом. | [FIX-024](fixes/FIX-024-expenses-payments-reconciliation.md) |
| `/finance/expenses` | [Маршрут](../../apps/web/app/(workspace)/finance/expenses/page.tsx) · [Expenses](../../apps/web/features/finance/Expenses.tsx) | Ручной расход, статья, дата, источник и распределение отделены от правил маппинга. | [FIX-024](fixes/FIX-024-expenses-payments-reconciliation.md) |
| `/finance/lot-costs` | [Маршрут](../../apps/web/app/(workspace)/finance/lot-costs/page.tsx) · [LotCosts](../../apps/web/features/finance/LotCosts.tsx) | Точная партия, база, статьи, распределение копеек и фиксация; изменение базы требует явного пересчёта. | [FIX-024](fixes/FIX-024-expenses-payments-reconciliation.md) |
| `/finance/ozon-fees` | [Маршрут](../../apps/web/app/(workspace)/finance/ozon-fees/page.tsx) · [OzonFees](../../apps/web/features/finance/OzonFees.tsx) | Статьи удержаний, кабинет/период и итог сходятся с исходным отчётом. | [FIX-023](fixes/FIX-023-finance-metrics.md) |
| `/finance` | [Маршрут](../../apps/web/app/(workspace)/finance/page.tsx) · [Finance](../../apps/web/features/finance/Finance.tsx) | Прибыль и составляющие сверяются с детализацией; видны период, полнота и исходные ограничения. | [FIX-023](fixes/FIX-023-finance-metrics.md) |
| `/finance/payouts` | [Маршрут](../../apps/web/app/(workspace)/finance/payouts/page.tsx) · [Payouts](../../apps/web/features/finance/Payouts.tsx) | Ожидаемая выплата, начисления и реальные поступления различимы; частичная сверка сохраняется. | [FIX-024](fixes/FIX-024-expenses-payments-reconciliation.md) |
| `/finance/payouts/register` | [Маршрут](../../apps/web/app/(workspace)/finance/payouts/register/page.tsx) · [PayoutRegister](../../apps/web/features/finance/PayoutRegister.tsx) | Поступление имеет дату/сумму/источник и остаток сверки; нет двойного учёта при повторе. | [FIX-024](fixes/FIX-024-expenses-payments-reconciliation.md) |
| `/finance/unit` | [Маршрут](../../apps/web/app/(workspace)/finance/unit/page.tsx) · [Prices](../../apps/web/features/sales/Prices.tsx) | Цена/выплата/себестоимость/прибыль товара различимы; нет расчёта прибыли по неизвестной себестоимости. | [FIX-023](fixes/FIX-023-finance-metrics.md) |

## Команда и процессы

[Команда и процессы](blocks/08-team-and-processes.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/team/knowledge` | [Маршрут](../../apps/web/app/(workspace)/team/knowledge/page.tsx) · [Knowledge](../../apps/web/features/team/Knowledge.tsx) | Поиск/версия/история документа и связь с процессом; длинный текст защищён при закрытии. | [FIX-026](fixes/FIX-026-processes-and-knowledge.md) |
| `/team` | [Маршрут](../../apps/web/app/(workspace)/team/page.tsx) · [Team](../../apps/web/features/workspace/Team.tsx) | Состав команды, задачи/просрочка и переходы понятны; сводка не выдаёт роль за конкретного человека. | [FIX-025](fixes/FIX-025-team-people-workload.md) |
| `/team/people` | [Маршрут](../../apps/web/app/(workspace)/team/people/page.tsx) · [People](../../apps/web/features/team/People.tsx) | Профиль/роль/статус сотрудника, изменение доступа и деактивация имеют понятные последствия. | [FIX-025](fixes/FIX-025-team-people-workload.md) |
| `/team/processes` | [Маршрут](../../apps/web/app/(workspace)/team/processes/page.tsx) · [Processes](../../apps/web/features/team/Processes.tsx) | Этапы, роли, версия процесса и связанные задачи/регламенты составляют рабочий маршрут. | [FIX-026](fixes/FIX-026-processes-and-knowledge.md) |
| `/team/rules` | [Маршрут](../../apps/web/app/(workspace)/team/rules/page.tsx) · [TaskRules](../../apps/web/features/team/TaskRules.tsx) | Действующие правила, область и влияние на новые задачи видны; сохранение использует наблюдаемую версию. | [FIX-026](fixes/FIX-026-processes-and-knowledge.md) |
| `/team/time` | [Маршрут](../../apps/web/app/(workspace)/team/time/page.tsx) · [TeamTime](../../apps/web/features/team/TeamTime.tsx) | Единицы и полнота замеров, ручные корректировки и связь с задачами понятны. | [FIX-025](fixes/FIX-025-team-people-workload.md) |
| `/team/workload` | [Маршрут](../../apps/web/app/(workspace)/team/workload/page.tsx) · [Workload](../../apps/web/features/team/Workload.tsx) | Нагрузка сверяется с задачами того же сотрудника/роли; есть нераспределённые задачи и выбранный период. | [FIX-025](fixes/FIX-025-team-people-workload.md) |

## Настройки и система

[Настройки и система](blocks/09-settings-and-system.md)

| Экран | Входной файл и основной компонент | Вопрос приёмки | Работа |
|---|---|---|---|
| `/settings/access` | [Маршрут](../../apps/web/app/(workspace)/settings/access/page.tsx) · [Access](../../apps/web/features/settings/Access.tsx) | Роли/политики и строковые ограничения объяснены; изменение реально влияет на API и новые действия. | [FIX-027](fixes/FIX-027-access-notifications-sessions.md) |
| `/settings/audit` | [Маршрут](../../apps/web/app/(workspace)/settings/audit/page.tsx) · [Audit](../../apps/web/features/settings/Audit.tsx) | Есть дата, инициатор, сущность, действие и детали; фильтры/пустой поиск/экспорт предсказуемы. | [FIX-028](fixes/FIX-028-integrations-and-system.md) |
| `/settings/automation` | [Маршрут](../../apps/web/app/(workspace)/settings/automation/page.tsx) · [Automation](../../apps/web/features/workspace/Automation.tsx) | У правила видны режим, условия, область и последний результат; просмотр не запускает обработку. | [FIX-027](fixes/FIX-027-access-notifications-sessions.md) |
| `/settings/calendar` | [Маршрут](../../apps/web/app/(workspace)/settings/calendar/page.tsx) · [Calendar](../../apps/web/features/settings/Calendar.tsx) | Показан график команды и его действие на новые автоматические сроки, а не список задач. | [FIX-027](fixes/FIX-027-access-notifications-sessions.md) |
| `/settings/integrations` | [Маршрут](../../apps/web/app/(workspace)/settings/integrations/page.tsx) · [Integrations](../../apps/web/features/workspace/Integrations.tsx) | Настроено/нет данных/ошибка/последняя загрузка основаны на факте, ручной обмен отделён от автоматического. | [FIX-028](fixes/FIX-028-integrations-and-system.md) |
| `/settings/launch` | [Маршрут](../../apps/web/app/(workspace)/settings/launch/page.tsx) · [Launch](../../apps/web/features/settings/Launch.tsx) | Готовность запуска подтверждается конкретными пунктами и входными данными организации. | [FIX-014](fixes/FIX-014-samples-and-launch.md), [FIX-028](fixes/FIX-028-integrations-and-system.md) |
| `/settings/notifications` | [Маршрут](../../apps/web/app/(workspace)/settings/notifications/page.tsx) · [Notifications](../../apps/web/features/settings/Notifications.tsx) | Личная настройка/роль/организация и доступный канал доставки разделены. | [FIX-027](fixes/FIX-027-access-notifications-sessions.md) |
| `/settings/onec` | [Маршрут](../../apps/web/app/(workspace)/settings/onec/page.tsx) · [OnecStock](../../apps/web/features/settings/OnecStock.tsx) | Формат файла/сопоставление/ошибки/дата загрузки объяснены; наличие формы не выдаётся за автоматическую синхронизацию. | [FIX-028](fixes/FIX-028-integrations-and-system.md) |
| `/settings` | [Маршрут](../../apps/web/app/(workspace)/settings/page.tsx) · [SettingsHome](../../apps/web/features/workspace/SettingsHome.tsx) | Понятно, какие подключения/правила настроены, какие требуют действий и кто может их изменить. | [FIX-028](fixes/FIX-028-integrations-and-system.md) |
| `/settings/sessions` | [Маршрут](../../apps/web/app/(workspace)/settings/sessions/page.tsx) · [Sessions](../../apps/web/features/settings/Sessions.tsx) | Текущая и остальные сессии различимы; завершение собственного входа объясняет повторный вход. | [FIX-027](fixes/FIX-027-access-notifications-sessions.md) |
| `/settings/system` | [Маршрут](../../apps/web/app/(workspace)/settings/system/page.tsx) · [System](../../apps/web/features/settings/System.tsx) | Очередь, worker, повторы, версии и ошибки видны соответствующей роли; повтор является явным действием. | [FIX-028](fixes/FIX-028-integrations-and-system.md) |

## Вспомогательные точки входа

Эти элементы не входят в число 98 рабочих шаблонов и не должны исчезнуть из приёмки.

| Элемент | Что проверить | Работа |
|---|---|---|
| `/login` | Вход, ошибка, истёкший сеанс, возврат к исходному адресу; демонстрационный вход отличим от рабочего | FIX-002, FIX-005, FIX-027 |
| `/legacy/[[...screen]]` | Прямые адреса сохранены; допустимые роли, выбранная сущность и точка входа из нового меню | FIX-029 |
| Глобальный поиск | Фокус, клавиатура, результат и переход к точной сущности | FIX-005 |
| Колокольчик/внутренняя очередь | Непрочитанное, прочитанное, точная задача/документ и состояние доставки | FIX-005, FIX-027 |
| Magic Plus | Создание поверх каждого пространства без потери страницы и двойной записи | FIX-005, FIX-006 |
| Недоступный/несуществующий URL, истёкшие права | Понятная причина, корректный возврат и отсутствие чужих данных | FIX-002, FIX-005 |
| Загрузка и выгрузка файлов | Прогресс, ошибка, тип/размер, точная сущность, доступный результат | FIX-003, FIX-012, FIX-013, FIX-015 |

## Добавлено в FIX-029

| Экран | Точка входа / исходники | Предметная проверка | Карточка |
|---|---|---|---|
| `/tools/[tool]` | `apps/web/app/(workspace)/tools/[tool]/page.tsx`; `features/workspace/RetainedTool.tsx`; `components/Workspace.tsx` | Общая оболочка, разрешения, понятный заголовок и работа сохранённого инструмента; старые ссылки перенаправляются. | [FIX-029](fixes/FIX-029-legacy-tools.md) |

Исходный реестр включал 98 шаблонов; общий адрес специализированных инструментов добавил один динамический шаблон. Теперь 99: 85 статических и 14 динамических.
