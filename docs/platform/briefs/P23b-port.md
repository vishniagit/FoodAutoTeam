# P23b. Перенести правки P23 в 10 файлов, переписанных параллельными пакетами

Общие правила — `W3-common.md` (обязательно). **Порты:** vite 13144, uvicorn 13145. База — `platform/w3b` (в ней P14–P22, P24, P26/P26b, P27, P19 и **часть** P23).

## Ситуация
P23 (динамика, раскладка блоков, проваливание, справка; отчёт — `git show platform/P23:docs/platform/reports/P23.md`) слит в `platform/w3b`, кроме этих файлов — они возвращены к версии до P23, потому что параллельно их переписали P19/P20/P24/P26:
`sections/day/Day.tsx`, `sections/new-products/NewProducts.tsx`, `sections/products/ProductScreen.tsx`, `sections/products/shared.tsx`, `sections/reports/Dashboards.tsx`, `sections/reports/Reports.tsx`, `sections/sales/Sales.tsx`, `sections/supply/ProcurementSuppliers.tsx`, `sections/supply/Supply.tsx`, `ui/data.tsx`.
Изменения P23 в них: `git diff $(git merge-base platform/P23 platform/w3b~3) platform/P23 -- <файл>` (или `git log platform/P23 -1` → `git show platform/P23 -- <файл>`).

## Что сделать
1. По смыслу перенести правки P23 в текущие версии этих 10 файлов, **сохранив** всё, что сделали P19 (виды графиков, цвета), P20 (вкладки закупок), P24 (контекстные меню, массовые действия), P26b.
2. Сейчас красные из-за неполного переноса: `sections/sales/analytics.tsx` (тип пропсов) и `ui/components.test.tsx` («opens a registry row with one click…») — должны стать зелёными.
3. P23 откладывал «клик по точке графика → проваливание» до слияния с P19: подключи события точки/сегмента графика P19 (`ui/Chart.tsx`, `LiveChart`) к ссылкам P23 (площадка, категория/SKU, даты ряда) на главной, в продажах и финансах.
4. Мелкие замечания Claude по P23: в режиме «Настроить экран» подпись блока дублируется в его панели — оставить одну; в левом верхнем углу при открытой справке появляется висящая кнопка «Открыть» — убрать/привязать к своему месту.

## Приёмка
Как в `W3-common.md`; стенд уже на актуальной схеме. typecheck, lint, vitest (все), сборка, Playwright P19/P23/P24 — зелёные; снимки: раскладка «Моего дня», проваливание выручка → продажи → товар → назад, клик по точке графика, справка раздела. Отчёт `docs/platform/reports/P23b.md`.
