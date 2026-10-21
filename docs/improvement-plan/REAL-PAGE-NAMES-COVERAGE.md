# Проверка реальных заголовков после КФ11

`tests/real-route-names.test.tsx` импортирует настоящие `app/(workspace)/**/page.tsx`, рендерит их без `WorkspaceNavigationProvider` и сравнивает единственный H1 с именем маршрута. Проверяется состояние ожидания данных: запросы не выполняются. Это 32 варианта маршрутов Codex (включая обе очереди задач и главную) и 49 настоящих оболочек `RetainedTool`. Главная имеет динамическое имя «Сегодня, …»; при ожидании — «Сегодня».

`tests/real-page-names.test.tsx` дополнительно проверяет 10 настоящих экранов с полученными данными. Предметные взаимодействия проверяются существующими тестами каждого рабочего экрана. В `tests/page-name-ownership.ts` обе зоны явно разделены; новые маршруты Codex автоматически попадают в обязательный рендер. Синтетический рендер EntityHeader из `navigation-names.test.ts` удалён.

Ниже страницы Claude для дополнения реальным рендером; их реализация в этой задаче не изменялась:

| Маршрут | Имя |
| --- | --- |
| `/sales` | Продажи |
| `/supply` | Закупки и склад |
| `/finance` | Финансы |
| `/team` | Команда |
| `/settings` | Настройки |
| `/sales/signals` | Сигналы продаж |
| `/sales/prices` | Цены |
| `/sales/prices/index` | Индекс Ozon |
| `/sales/prices/preview` | Изменение цены |
| `/sales/prices/promos` | Акции WB |
| `/sales/reviews` | Отзывы |
| `/sales/reviews/drafts` | Черновики ответов |
| `/sales/reviews/questions` | Вопросы покупателей |
| `/sales/reviews/templates` | Шаблоны ответов |
| `/sales/reviews/insights` | Аналитика отзывов |
| `/sales/ads` | Реклама |
| `/sales/report` | Детальный отчёт |
| `/sales/focus` | Главное за неделю |
| `/sales/month` | Прогноз месяца |
| `/sales/trends` | Динамика продаж |
| `/sales/channels` | WB и Ozon |
| `/sales/abc` | ABC-анализ |
| `/sales/geo` | География продаж |
| `/sales/funnel` | Воронка WB |
| `/sales/price-effect` | Цена и продажи |
| `/sales/clients` | Клиенты и сделки |
| `/supply/orders` | Заказы поставщикам |
| `/supply/stock` | Остатки по складам |
| `/supply/warehouse` | Свой склад (1С) |
| `/supply/stuck` | Проблемный запас Ozon |
| `/supply/wb` | Запас на складах WB |
| `/supply/turnover` | Оборачиваемость запаса |
| `/supply/ozon` | Поставки на Ozon |
| `/supply/shipments` | Поставки |
| `/supply/suppliers` | Поставщики |
| `/supply/rfq` | Запросы КП |
| `/supply/sourcing` | Кто поставляет |
| `/supply/contracts` | Договоры |
| `/supply/lots` | Партии и сроки |
| `/finance/unit` | Юнит-экономика |
| `/finance/ozon-fees` | Удержания Ozon |
| `/finance/payouts` | Выплаты |
| `/finance/payouts/register` | Сверка выплат |
| `/finance/expenses` | Расходы |
| `/finance/cashflow` | Платежи |
| `/finance/lot-costs` | Себестоимость партий |
| `/team/workload` | Нагрузка |
| `/team/time` | Время команды |
| `/team/rules` | Правила задач |
| `/team/processes` | Процессы |
| `/team/knowledge` | База знаний |
| `/team/people` | Сотрудники |
| `/settings/integrations` | Подключения |
| `/settings/onec` | 1С: остатки склада |
| `/settings/automation` | Автоматизация |
| `/settings/access` | Доступы |
| `/settings/notifications` | Уведомления |
| `/settings/system` | Система |
| `/settings/launch` | Запуск системы |
| `/settings/audit` | Журнал действий |
| `/settings/sessions` | Сессии входа |

Карточка конкретного товара `/products/[sku]` и её вкладки (включая общий заголовок с именем товара), `/tasks/[id]`, карточки заказов и поставщиков имеют отдельные имена объектов, а не статическое имя маршрута. Для них сохраняются предметные тесты. Карточка товара и вкладки относятся к зоне Claude; `/tasks/[id]` использует проверенные в КФ7 `TaskDetail` и заголовок выбранной задачи.
