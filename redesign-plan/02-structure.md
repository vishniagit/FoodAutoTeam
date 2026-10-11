# 02. Новая структура сайта

## Принципы

1. **Разделы по работе, а не по модулям.** Человек ищет «товары», «закупки», «деньги», а не «core field provenance».
2. **Объект — главный.** У товара, поставщика, заказа поставщику, поставки, задачи есть **одна карточка** с вкладками. Все бывшие отдельные экраны про товар становятся вкладками или блоками карточки товара.
3. **Каждый экран — свой URL.** Ссылкой можно поделиться, «назад» работает, после обновления экран сохраняется.
4. **Рабочее отдельно от служебного.** Настройки, мониторинг, AI-шлюз, аудит — в разделе «Настройки», виден только админам.
5. **Не больше 6 пунктов в меню** + поиск + уведомления + профиль.

## Главное меню

```
┌─────────────────────────────┐
│  🏠 Мой день                 │  задачи, согласования, сигналы на сегодня
│  📦 Товары                   │  ассортимент, карточки, контент, запуск новинок
│  🛒 Продажи                  │  WB/Ozon: продажи, цены, реклама, отзывы, покупатели
│  🚚 Закупки и склад          │  потребность, поставщики, заказы, поставки, остатки
│  💰 Финансы                  │  P&L, юнит-экономика, выплаты, ДДС
│  👥 Команда                  │  задачи команды, нагрузка, процессы, знания
│  ─────────                   │
│  ⚙ Настройки (админ)        │  интеграции, доступы, правила автоматизации, система
└─────────────────────────────┘
   🔍 Поиск (Ctrl+K) · 🔔 Уведомления · 👤 Профиль
```

Пункт показывается, только если у роли есть хотя бы один доступный экран внутри.

## Карта URL

```
/                                → Мой день
/tasks                           → Мои задачи и согласования (лента + карточка справа)
/tasks/[id]                      → Карточка задачи с обсуждением

/products                        → Ассортимент: таблица SKU с фильтрами и статусами
/products/[sku]                  → Карточка товара (вкладки ниже)
/products/new                    → Запуск новинки (мастер)
/products/ideas                  → Идеи и тренд-радар
/products/content                → Очередь контента и дизайна
/products/quality                → Проблемы данных: несопоставленные, пустые поля, ошибки импорта

/sales                           → Сводка продаж WB + Ozon (дни, товары, каналы)
/sales/prices                    → Цены и акции
/sales/ads                       → Реклама и ДРР
/sales/reviews                   → Отзывы и вопросы покупателей
/sales/signals                   → Отклонения: падение продаж, рост возвратов, out-of-stock

/supply                          → Потребность: что и сколько заказать
/supply/orders                   → Заказы поставщикам
/supply/orders/[id]              → Карточка заказа
/supply/shipments                → Поставки на склады МП
/supply/stock                    → Остатки по складам и срокам годности
/supply/suppliers                → Поставщики
/supply/suppliers/[id]           → Карточка поставщика
/supply/rfq                      → Запросы КП и сравнение

/finance                         → P&L за период
/finance/unit                    → Юнит-экономика по SKU
/finance/payouts                 → Выплаты маркетплейсов и сверка
/finance/cashflow                → ДДС и платежи поставщикам
/finance/expenses                → Расходы и их разнесение

/team                            → Задачи команды (канбан/таблица по людям)
/team/workload                   → Нагрузка и трудозатраты
/team/processes                  → Процессы, RACI, типы задач
/team/knowledge                  → База знаний и регламенты
/team/people                     → Сотрудники и роли

/settings/integrations           → WB, Ozon, 1С, Битрикс24: статус, ключи, расписания
/settings/automation             → Правила автоматизации (вкл/выкл, пороги)
/settings/access                 → Роли, политики доступа, сессии
/settings/notifications          → Каналы и подписки
/settings/system                 → Очереди, метрики, аудит, хранение данных, AI
```

## Карточка товара `/products/[sku]`

Шапка (всегда видна): фото, название, внутренний код, статус (новинка / в продаже / вывод), бренд, **ключевые цифры за 30 дней**: продажи шт./₽ WB и Ozon, остаток и дней запаса, маржа, ДРР, рейтинг. Справа — кнопки главных действий и открытые задачи по товару.

| Вкладка | Что внутри | Бывшие экраны |
|---|---|---|
| Обзор | цифры, график продаж, сигналы, открытые задачи, последние события | sales-signals, role-dashboard (часть) |
| Данные | атрибуты, состав, КБЖУ, сроки, EAN, источник каждого поля | catalog, sku-attributes, core-field-provenance, food-specs, catalog-quality |
| Маркетплейсы | связи с nmID / offer_id, цены, статус карточек на WB и Ozon | marketplace-offers, catalog-export, catalog-extended-export |
| Контент | фото, инфографика, тексты, эксперименты, упаковка | content, designer, packaging, content-quality, content-experiments |
| Продажи | дни, каналы, возвраты, отзывы по товару | marketplace-sales, reviews, review-analysis |
| Запас | остатки по складам, партии, сроки, карантин, прогноз | marketplace-stocks, forecast-decisions, quality-expiry, quarantine, lot-allocations |
| Закупка | поставщики товара, условия, цены, история заказов | supplier-sku-conditions, procurement, rfqs |
| Экономика | себестоимость, комиссии, логистика, маржа, сценарии цены | price-economics, lot-costs, finance (часть) |
| Документы | декларации, сертификаты, маркировка | compliance, receipt-evidence, attachments |
| История | все изменения и решения по товару | audit, change-reviews |

Аналогично строятся карточки **поставщика** (контакты, товары, условия, КП, образцы, договоры, заказы, претензии) и **заказа поставщику** (позиции, оплаты, поставки, приёмка, документы).

## Перенос всех экранов

Ни одна функция не теряется: каждый из 85 экранов получает место. Колонка «Куда» — новый адрес или вкладка.

| Старый id | Куда |
|---|---|
| overview, team-digests, notifications | `/` Мой день, 🔔 |
| tasks, approvals, personal-delivery | `/tasks` |
| task-transitions | `/tasks/[id]` → история |
| catalog, sku-matrix, sku-launch | `/products`, `/products/new` |
| sku-attributes, core-field-provenance, food-specs, catalog-quality, quality, import-defects | `/products/[sku]` → Данные; сводно `/products/quality` |
| marketplace-offers, catalog-extended-export | `/products/[sku]` → Маркетплейсы; сводно `/products/quality` (несопоставленные) |
| ideas, radar | `/products/ideas` |
| content, designer, packaging, content-quality, content-experiments | `/products/content` + вкладка «Контент» |
| compliance, claim attachments | вкладка «Документы» |
| marketplace-sales, sales | `/sales` |
| sales-signals, change-reviews | `/sales/signals` |
| price-economics | `/sales/prices` + вкладка «Экономика» |
| reviews, review-analysis, buyer-conversations | `/sales/reviews` |
| crm | `/sales/customers` (если нужен) или архив в настройках |
| planning, forecast-decisions | `/supply` |
| forecast-quality, forecast-automation | `/supply` → «Точность прогноза»; правило в `/settings/automation` |
| procurement, order-payments | `/supply/orders` |
| shipment-plans | `/supply/shipments` |
| marketplace-stocks, quality-expiry, quarantine, disposal, lot-allocations | `/supply/stock` |
| suppliers, supplier-sku-conditions, samples, contracts | `/supply/suppliers/[id]` |
| rfqs | `/supply/rfq` |
| supply-risk | `/supply` → блок рисков + сигналы в «Мой день» |
| management-profit, finance, data-marts | `/finance` |
| lot-costs | `/finance/unit` |
| payout-reconciliation | `/finance/payouts` |
| finance-mapping | `/finance/expenses` |
| team, workload, time-norms, effort, monthly-adoption | `/team`, `/team/workload` |
| process-maps, task-types, process-uat, RACI | `/team/processes` |
| knowledge, assistant-tools | `/team/knowledge` |
| calendar | `/team` → календарь |
| marketplace-sources, integrations | `/settings/integrations` |
| automation, automatic-capture, rule-config | `/settings/automation` |
| access-policies, sessions, onboarding | `/settings/access` |
| notification-settings | `/settings/notifications` |
| queue-health, streams, request-metrics, audit, retention, pii-lifecycle, ai-gateway, prompts, dashboard-history | `/settings/system` |

## Глобальные элементы

- **Поиск Ctrl+K**: товары (по названию, коду, nmID, offer_id, EAN), поставщики, заказы, задачи, разделы. Результаты сгруппированы, Enter — переход в карточку.
- **Кнопка «+ Создать»** в шапке: задача, заказ поставщику, идея, товар — в зависимости от роли.
- **Уведомления**: колокольчик, каждое уведомление ведёт в конкретную карточку.
- **Контекст периода**: выбранный период (7/30/90 дней, месяц) сохраняется в URL `?from=&to=` и одинаково работает в продажах, финансах и карточке товара.
- **Хлебные крошки**: `Товары / Гранола с клюквой / Запас`.
