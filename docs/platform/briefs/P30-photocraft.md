# P30. PhotoCraft в платформе — как в старой версии

Статус: к выполнению (Claude, 16.11). База — `platform/w4`. Правила — `UI-common.md`, раздел «Запрещено» из `W3-common.md` (вызовы внешних сетей, `.env*`, юниты, боевая база, коммиты). **Порты:** vite 13166, uvicorn 13167.

## Что сказал владелец
«Photocraft работающий как в старой версии». В платформе сейчас есть только макетный редактор P10b (`apps/platform/src/sections/editor/*`), фоторедактора нет.

## Как это устроено в старом сайте (прочитай целиком)
- `apps/web/features/photo-editor/PhotoEditor.tsx`, `SourcePhotoPicker.tsx`, `CatalogChooser.tsx`, `image.ts`, `PhotoEditor.module.css`; страница `apps/web/app/(workspace)/products/editor/page.tsx`.
- PhotoCraft — закреплённая сторонняя WASM-сборка `storytold/photocraft` 0.9.0 (MIT/Apache). Устанавливается `tools/install-photocraft.py` в `apps/web/public/vendor/photocraft/` (в git **не** лежит). На сервере уже установлена: `/home/vishnia/Foodautoteam/apps/web/public/vendor/photocraft/`:
  - `index.html` — с подключённым `foodautoteam-bridge.js`;
  - `photocraft-web-*.js` и `*_bg.wasm` (25 МБ);
  - `fonts/`, `PROVENANCE.txt`, лицензии.

  Скачивать заново нельзя (внешняя сеть), копировать с этого пути можно.
- Мост `foodautoteam-bridge.js` работает через postMessage, канал `foodautoteam.photocraft.v1`:
  - iframe шлёт `ready`;
  - родитель отправляет `open` с байтами PNG;
  - iframe отвечает `delivered`;
  - при экспорте (File → Export → Quick Export) iframe перехватывает blob-ссылку и шлёт `export` с байтами или `export-error`.
- CSP старого сайта для `/vendor/photocraft/*` (`apps/web/proxy.ts`): `script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'`, `frame-ancestors 'self'`, `X-Frame-Options: SAMEORIGIN`. Остальной сайт — `DENY`.
- Сохранение: `POST /design/assets` (`sku_id`, `name`, `rights`, `png`) — новый ресурс товара, исходник не меняется.

## Что сделать
1. **Раздача файлов PhotoCraft платформой.**
   - Сборка платформы (`apps/platform`, vite) копирует папку PhotoCraft в `dist/vendor/photocraft/`. Источник — переменная `PHOTOCRAFT_SRC`; по умолчанию `../web/public/vendor/photocraft`, если папки нет — `$HOME/Foodautoteam/apps/web/public/vendor/photocraft`.
   - Перед копированием сверить SHA-256 файлов js/wasm/index.html с закреплённым манифестом в репозитории (`apps/platform/photocraft.manifest.json`, значения посчитай с серверной копии).
   - Нет папки или не совпала сумма → сборка **не падает**, пишет предупреждение, а редактор показывает «PhotoCraft не установлен на сервере» с инструкцией для администратора.
   - wasm не попадает в precache PWA (workbox). Для хэшированных имён — `Cache-Control: immutable`.
   - `platform_main` для пути `/vendor/photocraft/*` отдаёт отдельную CSP как в старом сайте (`wasm-unsafe-eval`, `frame-ancestors 'self'`) и `X-Frame-Options: SAMEORIGIN`. Остальная платформа сохраняет `frame-ancestors 'none'`. Тест на заголовки обоих путей.
2. **Режим «Фото (PhotoCraft)» в разделе «Редактор».**
   - Переключатель режимов «Макет карточки» (P10b) / «Фото». Адрес `?mode=photo&sku=…&asset=…`, состояние восстанавливается после перезагрузки.
   - Поток старого `PhotoEditor` полностью:
     - выбор товара (поиск по каталогу);
     - выбор исходного фото из ресурсов товара с пагинацией или загрузка файла;
     - нормализация (PNG ≤ 2000 px, ≤ 8 МБ, проверки как в `image.ts`);
     - открытие в iframe через мост;
     - статусы «Загрузка редактора… / Редактор готов / Фото передано»;
     - через 45 с — «Перезапустить»;
     - полноэкранный режим;
     - получение экспорта, предпросмотр результата, «Загрузить результат» вручную как запасной путь;
     - поля «Название» и «Права на изображение»;
     - «Сохранить в товар» (право `design.write`, иначе объяснение);
     - предупреждение о несохранённых изменениях при уходе (beforeunload и навигация внутри SPA).
   - Используй v3-витрины, если они есть для ресурсов дизайна. Если нет — добавь тонкие `/v3/design/assets` (список по SKU с курсором, метаданные, байты изображения, создание) поверх существующих сервисов с теми же правами и аудитом, плюс тесты.
   - Раскладка — полноэкранная рабочая область. Боковая панель «Исходник / Результат» — сворачиваемый ящик справа, как в старом. На 390 px — подсказка повернуть экран и ползунок прокрутки холста.
3. **Входы:**
   - в карточке товара (вкладка медиа/фото) у каждого изображения кнопка «Редактировать в PhotoCraft» → `editor?mode=photo&sku=&asset=`;
   - в шаге фото фабрики карточек — «Открыть в PhotoCraft» с выбранным SKU;
   - стартовый экран редактора — плитка «Фоторедактор».
4. **После сохранения** ресурс виден в медиатеке товара. Его можно выбрать в макете P10b и в фабрике; публикация по P10c не меняется.

## Приёмка
- Playwright на своём API и своей сборке, с реальными файлами PhotoCraft:
  - открыть товар → фото → iframe получает `ready` и `delivered`;
  - экспорт: нажать Quick Export в интерфейсе PhotoCraft, если это реально; иначе отправить из iframe сообщение `export` тем же мостом. Метод записать в отчёт;
  - предпросмотр → сохранить → ресурс появился у товара;
  - роль без `design.write` — сохранение недоступно с объяснением;
  - заголовки CSP обоих путей.
- Vitest: проверка сообщений моста (чужой origin, чужой documentId, лимиты размера), нормализация.
- Визуальный обход: `bash tools/ui-check/sweep.sh` с `BASE` своего vite, `ROUTES=/editor`, 3 ширины × 2 темы — 0 дефектов (кроме содержимого iframe).
- Пары снимков «старый сайт ↔ платформа» для 1440 и 390.
- typecheck, lint, vitest, сборка, pytest новых и затронутых модулей, OpenAPI (`scripts/export_openapi.py`, `generate:api`, `tools/api-types generate`), `tests/test_openapi_snapshot.py`, R4-матрица маршрутов (`tests/test_platform_f4_route_matrix.py`: новые маршруты добавить в `tests/fixtures/platform_f4_route_matrix.json` с правами как у старых операций, в отчёте — таблица).
- Отчёт `docs/platform/reports/P30.md` с таблицей «старая функция → где в платформе».
