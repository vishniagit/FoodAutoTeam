# Справочник контрактов: WB поисковые запросы, WB Продвижение, Ozon Performance (20.11.2026)

Справочник собран по официальным спецификациям. Ни один эндпоинт площадок при этом не вызывался. Где есть пометка «unverified», значение не подтверждено официальной документацией. Такие места проверяет Claude при первом боевом прогоне.

**Источники:**
- **WB:** официальные YAML — `https://dev.wildberries.ru/api/swagger/yaml/ru/11-analytics.yaml`, `08-promotion.yaml`, `01-general.yaml`. История снимков спецификации — github MissiaL/wildberries-api, апрель–октябрь 2026.
- **Ozon Performance:** зеркало официального `docs.ozon.ru/api/performance/swagger.json` от 18.10.2026 (github MissiaL/ozon-api).

**Типы токенов WB** (поле токена `acc`):
- 3 — персональный, 4 — сервисный, 1 — базовый, 2 — тестовый.
- «P/S/BS» в таблицах — персональный, сервисный и базовый с секретом. Лимиты у них одинаковые.
- **Базовый** токен: сильно урезанные часовые лимиты. Если у метода есть `x-token-types` без basic, базовым токеном его вызвать нельзя.
- Все методы рекламы требуют категорию «Продвижение».
- Единицы: «базовые единицы» — рубли; `*_kopecks`, `bidKopecks`, `bidMinorUnits` — копейки (0,01 валюты профиля).

## 1. WB «Поисковые запросы по вашим товарам»
- **Хост:** `https://seller-analytics-api.wildberries.ru`. Категория токена — «Аналитика».
- **Нужна подписка «Джем»** («Вы можете использовать эти методы только с подпиской Джем»). Ответ 403 может означать, что подписки нет.
  - Проверка подписки — `GET https://common-api.wildberries.ru/api/common/v1/subscriptions`, только сервисный токен. Возвращает `state` (active/inactive), `activationSource`, `level` (standard/advanced/premium), `since`, `till`.
- **Лимиты** — одинаковые для всех 5 методов:
  - P/S/BS: 3 в минуту (интервал 20 с, burst 3);
  - **базовый: 1 в час**.
- **Данные:** обновляются раз в 2 часа, глубина — до 365 дней.

**Общие поля запроса:**
- `currentPeriod{start*, end*}` — даты, обязательно.
- `pastPeriod{start, end}` — не длиннее текущего периода и заканчивается до `currentPeriod.start`.
- `includeSubstitutedSKUs`, `includeSearchTexts` — bool, по умолчанию true; оба false нельзя.
- `positionCluster`: `all | firstHundred | secondHundred | below`.
- `orderBy{field, mode: asc|desc}*`.
- `limit*` (до 1000), `offset*`.

Метрика в ответах — объект `{current: int, dynamics: int (% изменения)}`, если не сказано иное.

1. **`POST /api/v2/search-report/report`** — главная.
   - Фильтры: `nmIds[]`, `subjectIds[]`, `brandNames[]`, `tagIds[]`.
   - Поля сортировки: `avgPosition, openCard, addToCart, openToCart, orders, cartToOrder, visibility, minPrice, maxPrice`.
   - Ответ `data`:
     - `commonInfo{supplierRating{current: float, dynamics}, advertisedProducts, totalProducts}`;
     - `positionInfo{average, median, chartItems[{dt, average, median}], clusters{firstHundred, secondHundred, below}}`;
     - `visibilityInfo{visibility, openCard, byDay|byWeek|byMonth[{dt, visibility: int %, open: int}]}`;
     - `groups[{subjectName, subjectId, brandName, tagName, tagId, metrics{avgPosition, openCard, addToCart, openToCart, orders, cartToOrder, visibility}, items[]}]`;
     - `currency`.
   - Элемент `items[]`: `nmId, name, vendorCode, subjectName, brandName, mainPhoto, isAdvertised, isSubstitutedSKU, isCardRated, rating: float, feedbackRating: float, price{minPrice, maxPrice}` и те же 7 метрик.
2. **`POST /api/v2/search-report/table/groups`** — те же фильтры. Пагинация работает только с фильтром бренда, предмета или тега. Ответ: `data.groups[]`, `currency`.
3. **`POST /api/v2/search-report/table/details`** — группа (`subjectId`, `brandName`, `tagId`) или `nmIds[]` (до 50). Ответ: `data.products[]` (структура `items`), `currency`.
4. **`POST /api/v2/search-report/product/search-texts`** — топ запросов по товару.
   - Запрос:
     - `nmIds*` (до 50);
     - `topOrderBy*`: `openCard | addToCart | openToCart | orders | cartToOrder`;
     - `orderBy*`, флаги `include*`;
     - `limit*`: 1–30 на тарифе Standard, до 100 на Advanced и Premium.
   - Ответ `data.items[]`:
     - `text: string, nmId, subjectName, brandName, vendorCode, name, isCardRated, rating, feedbackRating, price{minPrice, maxPrice}`;
     - `frequency{current, dynamics}`, `weekFrequency: int`;
     - `medianPosition{current, dynamics}` — только позиции, после которых был переход или корзина;
     - `avgPosition{current, dynamics}`;
     - `openCard, addToCart, openToCart, orders, cartToOrder` — `{current, dynamics, percentile}`; `percentile` — на сколько % карточка лучше конкурентов по запросу;
     - `visibility{current, dynamics}`;
     - и `currency`.
5. **`POST /api/v2/search-report/product/orders`** — заказы и позиции по запросам по дням.
   - Запрос: `period{start, end}` (до 7 дней, в пределах 365), `nmId*`, `searchTexts*` (1–30; до 100 на Advanced и Premium).
   - Ответ: `data.total[{dt, avgPosition: int, orders: int}]`, `data.items[{text, frequency: int, dateItems[{dt, avgPosition, orders}]}]`.

**Альтернатива — CSV:** `POST /api/v2/nm-report/downloads`, `reportType = SEARCH_QUERIES_PREMIUM_REPORT_GROUP | _PRODUCT | _TEXT`.
- Тоже нужен Джем, те же лимиты.
- Колонки `_TEXT`: Text, NmID, Frequency, MedianPosition, AveragePosition, OpenCard, AddToCart, OpenToCart, Orders, CartToOrder, Visibility, их `*Past`-версии, Currency.

## 2. WB Продвижение
- **Хост:** `https://advert-api.wildberries.ru`.
- **Скорость данных:** статистика синхронизируется каждые 3 мин, статусы — каждую минуту, ставки применяются за 30 с.
- **Тип кампании:** 9 — единая и ручная ставка; 8 — устаревший.
- **Статусы:** 4 — готова, 7 — завершена, 9 — активна, 11 — на паузе.

### 2a. Кластеры (действующие методы)

| Метод | Контракт | Лимиты |
|---|---|---|
| `POST /adv/v0/normquery/stats` | Тело: `from*`, `to*` (date), `items*[{advert_id, nm_id}]` (до 100). Ответ: `stats[{advert_id, nm_id, stats[{norm_query: str, views: int\|null (null для cpc), clicks, atbs, orders, ctr: double\|null, cpc: double, cpm: double\|null, avg_pos: double, shks, spend: double, currency}]}]` | P/S/BS 10/мин (burst 20); **базовый 5/ч** |
| `POST /adv/v1/normquery/stats` (по дням) | Тело: `from`, `to`, `items[{advertId, nmId}]` (до 100). Ответ: `items[{advertId, nmId, dailyStats[{date, stat{normQuery, views\|null, clicks, atbs, orders, ctr\|null, cpc, cpm\|null, avgPos, shks, spend}}]}]` | P/S/BS 10/мин; **базовый 2/ч** |
| `POST /adv/v0/normquery/list` | Тело: `items[{advertId, nmId}]` (до 100). Ответ: `items[{advertId, nmId, normQueries{active[], excluded[], archived[]}}]`. Только кластеры от 100 показов | P/S/BS 5/с; базовый 5/ч |
| `GET /api/advert/v0/positions` | `advertIds*` (до 50), `nmIds`, `beginDate*`, `endDate*`. Ответ: `rows[{advertId, nmId, date, posMedian, posNoboostMedian, posMedianDiff, ranges[{range, views, viewsShare, viewsNoBoost, clicks, clicksShare, ctr}]}]` | **Только персональный и сервисный**; 10/мин |

**Удалены, не использовать:** `/adv/v0/stats/keywords`, `/adv/v1/stat/words`, `/adv/v2/auto/stat-words`, `/adv/v1/search/set-excluded`, `/adv/v1/auto/set-excluded`, старый `PATCH /adv/v0/bids`, `GET /adv/v1/budget`.

### 2b. Зоны показов
- **`GET /adv/v3/fullstats`** (используется сейчас) зон не делит: `apps.appType` — это платформа (1 — сайт, 32 — Android, 64 — iOS).
- **`GET /api/advert/v4/fullstats`** делит.
  - Запрос: `advertIds*` (массив, до 50), `beginDate*`, `endDate*`; до 31 дня.
  - Ответ: `rows[{advertId, nmId, date, placement: "search"|"recommendation", conversionType: "direct"|"multicard"|"associated", currency, views, clicks, ctr, cpc, sum, atbs, orders, cr, shks, sumPrice, canceled, avgPos}]`.
    - `clicks` и `sum` — только для `direct`.
    - `avgPos` — только для `search` + `direct`.
  - Лимиты: P/S/BS 3/мин; **базовый 1/ч**.

### 2c. Ставки
- **`GET /api/advert/v3/adverts`** — ставки по товару.
  - Запрос: `advertIds`, либо `statuses`, `paymentType` (cpm|cpc), `limit` (1–50), `next`.
  - Ответ: `adverts[{advertId, status, timestamps{created, updated, started, ended}, settings{paymentType, name, placements[search|recommendations|combined]}, nms[{nmId, subject{id, name}, bids[{type: search|recommendations|combined, value: int}]}], currency, restrictions{canChangeNms}}], next`.
  - Единица `value` не указана, вероятно копейки — unverified.
  - Лимиты: P/S/BS 5/с; **базовый 1/ч**.
  - `GET /api/advert/v2/adverts` устарел, отключат 10 января (вероятно, 2027 — unverified).
- **`POST /adv/v0/normquery/get-bids`** — ставки по кластерам.
  - Тело: `items[{advert_id, nm_id}]` (до 100).
  - Ответ: `bids[{advert_id, nm_id, norm_query, bid (₽ за 1000 показов), bid_kopecks, currency}]`.
  - Лимиты: P/S/BS 5/с; базовый 5/ч.
- **`PATCH /api/advert/v1/bids`** — изменить ставку товара.
  - Тело: `bids[{advert_id, nm_bids[{nm_id, bid_kopecks, placement: search|recommendations (ручная) | combined (единая)}]}]`, до 50 кампаний × 50 nm.
  - Статусы 4, 9, 11. Лимиты: P/S/BS 5/с; **базовый 2/ч**.
- **`POST /adv/v0/normquery/bids`** — ставки кластеров в рублях.
  - Тело: `bids[{advert_id, nm_id, norm_query, bid}]` (до 100).
  - Лимиты: P/S/BS 2/с; **базовый 5/ч**.
  - Метод `POST /api/advert/v1/normquery/bids` (`bidMinorUnits`) работает только с персональным и сервисным токеном.
- **`DELETE /adv/v0/normquery/bids`** — тело `bids[{advert_id, nm_id, norm_query}]`. Лимиты: базовый 5/ч.
- **`POST /api/advert/v1/bids/min`** — минимальные ставки.
  - Тело: `advert_id*`, `nm_ids*[]`, `payment_type*` (cpm|cpc), `placement_types*[combined|search|recommendation]`.
  - Ответ: `bids[{nm_id, bids[{type, value (копейки), currency}]}]`.
  - Лимиты: базовый 5/ч.
- **`GET /api/advert/v0/bids/recommendations?nmId=&advertId=`** — рекомендованные ставки.
  - CPM: `{advertId, nmId, paymentType: "cpm", base{competitiveBid, leadersBid, top2}{bidKopecks}, normQueries[{normQuery, reachMax|reachMedium|reachMin{bidKopecks, bidKopecksMin}}]}`.
  - CPC: `{…, paymentType: "cpc", levels[{range1To2, range3To10, range11To34}{bidKopecks}]}`.
  - Лимиты: базовый 20/ч.
- **`GET /api/advert/v1/config`** — шаги ставок и минимумы. Только персональный и сервисный токен.

### 2d. Минус-фразы
- **`POST /adv/v0/normquery/get-minus`.**
  - Тело: `items[{advert_id, nm_id}]` (до 100).
  - Ответ: `items[{advert_id, nm_id, norm_queries: string[]}]`.
- **`POST /adv/v0/normquery/set-minus`.**
  - Тело: `{advert_id*, nm_id*, norm_queries*: string[] (до 1000)}`.
  - **Заменяет весь список.** Пустой массив удаляет все минус-фразы.
- **Лимиты обоих:** P/S/BS 5/с; базовый 5/ч.

### 2e. Прочее
- **Запуск, пауза, стоп:** `GET /adv/v0/start|pause|stop?id=`. Базовый токен: 5/ч.
- **`POST /api/advert/v2/budget`** — тело `advertIds[]` (1–50), ответ `adverts[{advertId, currency, total (₽)}]`. Базовый токен: 4/ч.
- **`GET /adv/v1/promotion/count`** — список кампаний. Базовый токен: 4/ч.
- **Дневные лимиты** (`/api/advert/v0/daily-limits`) — только персональный и сервисный токен.
- **Расписания показов в API нет.**

## 3. Ozon Performance
- **Хост:** `https://api-performance.ozon.ru`.
- **Авторизация:** `POST /api/client/token` `{client_id, client_secret, grant_type: "client_credentials"}` → `{access_token, expires_in: 1800, token_type: "Bearer"}`.
- **Лимиты:**
  - 100 000 запросов в сутки;
  - выгрузки статистики: не больше min(активные кампании × 240, 2000) в сутки, до 62 дней и 10 кампаний за выгрузку, одновременно 1 на аккаунт;
  - `statistics/campaign/product` и `statistics/products/sku` лимиты не расходуют.

**Кампании:**
- **`GET /api/client/campaign`.**
  - Запрос: `campaignIds[]`, `advObjectType` (SKU, BANNER, SEARCH_PROMO, VIDEO_BANNER), `state`, `page`, `pageSize`.
  - Ответ: `list[{id, paymentType: CPC|CPM|CPO, title, state, advObjectType, fromDate, toDate, autostopStatus, isAutocreated, budget, dailyBudget, weeklyBudget, placement, productAutopilotStrategy, autopilot{categoryId, skuAddMode}, createdAt, updatedAt, productCampaignMode: AUTO|MANUAL}]`.
  - **Бюджеты — строки в миллионных долях рубля.**
- **`placement`:** `PLACEMENT_PDP`, `PLACEMENT_SEARCH_AND_CATEGORY`, `PLACEMENT_TOP_PROMOTION`, `PLACEMENT_OVERTOP`, `PLACEMENT_TAKEOVER`, `PLACEMENT_TILE_MAIN`.
- **Стратегии:** `MAX_VIEWS`, `MAX_CLICKS`, `TOP_MAX_CLICKS`, `TAKEOVER`, `TOP_PROMOTION`, `TARGET_BIDS`, `TARGET_CIR`, `NO_AUTO_STRATEGY`.
- **Управление кампанией:**
  - `POST /api/client/campaign/{id}/activate` и `/deactivate`;
  - `PATCH /api/client/campaign/{id}` — даты, `budget`, `weeklyBudget`, `autopilot`.

**Синхронная статистика.** Ответ — CSV; суффикс `/json` даёт JSON. Без дат берутся последние 7 дней.

| Метод | Параметры | Содержимое |
|---|---|---|
| `GET /api/client/statistics/daily` | `campaignIds[]`, `dateFrom`, `dateTo` | Кампания, название, дата, показы, клики, расход ₽, заказы шт, заказы ₽ |
| `GET /api/client/statistics/expense` | те же | Расход, из них со счёта и бонусами |
| `GET /api/client/statistics/campaign/product` | те же | Итоги CPC-кампаний: бюджеты, расход, показы, клики, корзины, CTR, средний CPC, заказы, ДРР. Лимиты не расходует |

- В примерах кода для `daily` и `expense` параметр называется `campaigns` — unverified. Поддержи оба варианта.

**По SKU:**
- **`POST /api/client/statistics/products/sku`** — лимиты не расходует.
  - Тело: `{campaignIds[], dateFrom, dateTo}`, `dateFrom` не раньше вчерашнего дня.
  - Ответ: `rows[{campaignId, sku, date, dateAdded, views, clicks, ctr, avgCpc, expense, toCart, orders, sales, modelOrders, modelSales, price, drr}]`. Большинство чисел — строки.

**Асинхронная статистика:** `POST /api/client/statistics` → UUID → `GET /api/client/statistics/{UUID}` (state) → `GET /api/client/statistics/report?UUID=`. Фразы — `POST /api/client/statistics/phrases`: в тесте, колонки не описаны, **не подключаем**.

**Ставки CPC-кампании** (для будущего биддера):
- **Чтение:** `GET /api/client/campaign/{id}/v2/products` → `products[{sku, bid, targetCir, title, topPosition}]`.
- **Изменение:** `PUT /api/client/campaign/{id}/products`. **Перезаписывает** стоп-слова и ставки фраз.
  - `bid` — для стратегии «средняя стоимость клика»; единица, вероятно, миллионные доли рубля (unverified).
  - `targetCir` — для стратегии «целевой расход».
  - `topPosition` — для стратегии «вывод в топ».
- **Конкурентная ставка:** `GET /api/client/campaign/{id}/products/bids/competitive?skus=` (до 200).
- **Минимальная ставка:** `POST /api/client/min/sku`.
- **Минимум и максимум по категориям:** `GET /api/client/limits/list`.
- **Оплата за заказ:** ставку конкретного SKU через API не задать — `search_promo/v2/bids/set` устарел без замены. Остался только `all_sku_promo/set_bid` для режима «все товары».

## Выводы для проекта
1. Поисковым запросам WB нужен Джем. С базовым токеном — 1 запрос в час на метод.
2. Базовому токену недоступны `/api/advert/v1/normquery/bids`, `/api/advert/v1/config`, `daily-limits`, `/api/advert/v0/positions`. Ставки кластеров с базовым токеном — через `/adv/v0/normquery/bids` (рубли, 5 в час).
3. Деление «поиск/рекомендации» есть только в `/api/advert/v4/fullstats`.
4. Ключевая статистика — только по кластерам (`normquery/*`). Старые `stat/words`, `stats/keywords` и `set-excluded` удалены.
5. У Ozon нет установки ставки «оплаты за заказ» для отдельного SKU.
