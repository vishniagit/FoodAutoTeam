# 07. Архитектура frontend

> Перед реализацией прочитать документацию Next.js 16 в `apps/web/node_modules/next/dist/docs/` — в версии 16 есть отличия от привычного App Router (см. `apps/web/AGENTS.md`). Всё ниже проверять по ней.

## Проблема

`components/Workspace.tsx` — одна клиентская страница, внутри `useState(page)` и ~85 веток рендера. Нет URL, все экраны в одном бандле, общее состояние (`listRevision`, `catalogRevision`, `toast`) передаётся через пропсы, ~30 глобальных CSS-файлов конфликтуют.

## Целевая структура

```
apps/web/
  app/
    layout.tsx                  ← html, шрифт, тема, провайдеры
    (auth)/login/page.tsx
    (workspace)/
      layout.tsx                ← AppShell: меню, шапка, поиск, уведомления
      page.tsx                  ← Мой день
      tasks/page.tsx, tasks/[id]/page.tsx
      products/page.tsx
      products/[sku]/layout.tsx ← шапка карточки + вкладки
      products/[sku]/page.tsx   ← Обзор
      products/[sku]/data/page.tsx … /history/page.tsx
      products/new/page.tsx, ideas/, content/, quality/
      sales/…, supply/…, finance/…, team/…
      settings/…
  features/                     ← бизнес-модули (перенос из components/)
    products/  sales/  supply/  finance/  team/  tasks/  settings/
      components/  hooks/  api.ts  types.ts
  ui/                           ← дизайн-система (03-ux-design.md)
    tokens.css  Button.tsx  DataTable.tsx  KpiTile.tsx  EntityHeader.tsx …
  lib/
    api.ts                      ← fetch-клиент (есть), + типы из OpenAPI
    query.ts                    ← TanStack Query client
    nav.ts                      ← единая карта меню и прав (из WorkspaceNavigation + workspaceScenarios)
    format.ts                   ← деньги, даты, проценты (ru-RU, Europe/Moscow)
```

## Ключевые решения (оформить ADR)

| Вопрос | Решение | Почему |
|---|---|---|
| Маршрутизация | App Router, файловые маршруты, `layout` для оболочки и карточек | URL, «назад», код-сплиттинг, вложенные вкладки |
| Загрузка данных | TanStack Query на клиенте поверх существующего `lib/api.ts`; серверные компоненты — для оболочки и первой отрисовки, где это просто | кэш, повторные запросы, инвалидация вместо `listRevision`-счётчиков |
| Типы API | генерировать из `packages/shared-types/openapi.json` (`openapi-typescript`) | один источник правды, ошибки на этапе сборки |
| Состояние фильтров | в URL (`searchParams`) | ссылки, «назад», сохранённые виды |
| Стили | Tailwind 4 + токены; CSS-модули допустимы внутри `features/`; глобальные CSS удаляются по мере переноса | один визуальный язык |
| Таблицы | TanStack Table + виртуализация | 1000+ строк, сортировка, колонки |
| Графики | Recharts или ECharts — выбрать одну | единый стиль |
| Формы | react-hook-form + zod | валидация, единые ошибки |
| Права | `lib/nav.ts` — карта «маршрут → permission»; проверка в `layout` маршрута + API остаётся главной проверкой | правило CLAUDE.md |
| PWA | сохранить `manifest.ts`, service worker — только для оболочки и офлайн-страницы | |

## Backend: что добавить

Основные доменные API сохраняются. Для новой структуры нужны **агрегирующие** эндпоинты, чтобы экран делал 1–2 запроса, а не 10:

- `GET /v2/me/day` — блоки «Моего дня» для всех ролей пользователя;
- `GET /v2/products?filters…` — реестр SKU с ключевыми цифрами (продажи 30 дн, остаток, дни запаса, маржа, статусы каналов);
- `GET /v2/products/{sku}/summary` и по вкладкам `/data`, `/channels`, `/sales`, `/stock`, `/supply`, `/economics`, `/history`;
- `GET /v2/search?q=` — единый поиск;
- `GET /v2/integrations/status` — состояние всех потоков;
- `GET/PATCH /v2/automation/rules` — каталог правил из 06-automation.md.

Агрегаты строятся из существующих сервисов и витрин (`data_marts`), с tenant-фильтром и проверкой прав на каждом поле (финансовые поля — только при `finance.read`).

## План переноса (strangler)

1. Создать `(workspace)/layout.tsx` с новой оболочкой. Старый `Workspace.tsx` монтируется по маршруту `/legacy` и доступен из меню «Старый интерфейс» на время переноса.
2. Переносить раздел за разделом: новый маршрут → старый экран из `components/` оборачивается и используется как есть → затем переписывается на `ui/`.
3. Каждый перенесённый экран удаляется из `Workspace.tsx` и `workspaceGroups`.
4. Когда `Workspace.tsx` пуст — удалить его, `WorkspaceNavigation`, `WorkspaceSectionDirectory`, `WorkflowContext`, `workspaceScenarios`, старые глобальные CSS.

## Тесты

- Существующие ~1 тыс. frontend-тестов переносятся вместе с компонентами; тесты, проверяющие старую навигацию, заменяются тестами маршрутов.
- Playwright (`tools/browser-smoke`): сквозные сценарии из 04-roles-scenarios.md для каждой роли, десктоп и 390px.
- Визуальные снимки ключевых экранов (Мой день, реестр товаров, карточка товара).
- Проверки из CLAUDE.md: изоляция tenant, права на API, устаревшая версия, отсутствие данных.
