# SlimTeam Platform · P1, итерация 2

Vite + React 19, TypeScript strict. `/` и установленная PWA открывают «Мой день».
`/lab` — витрина 40 компонентов и контроль кириллицы. Прототипы:
`/lab/screens/{day,products,product,factory,editor,sales,reports,tables,pnl,tasks}`.

Два направления: `?direction=a|b`; темы: `?theme=light|dark`. Выбор, роль и плотность
сохраняются локально. Направления меняют значения токенов, разметка общая.

```bash
export PATH=$PWD/.tools/node/bin:$PWD/.tools/pnpm/node_modules/.bin:$PATH
export LD_LIBRARY_PATH=$PWD/.tools/browser-libs/root/usr/lib/x86_64-linux-gnu
pnpm install --frozen-lockfile
pnpm --filter platform dev # :13111
pnpm --filter platform typecheck
pnpm --filter platform lint
pnpm --filter platform test
pnpm --filter platform build
pnpm --filter platform test:browser # :13112, один worker; кадр + полная страница
pnpm --filter platform audit:bundle # чистота сборки и локальный HTTP Basic auth fixture :13116
pnpm --filter platform audit:palette # A/B × light/dark × 8 adjacent / 3 all-pairs
pnpm --filter platform audit:lighthouse # A/B × light/dark; :13113, CDP :13114
```

Если порты заняты другим стендом, задайте `P1_BROWSER_PORT=13117` для
`test:browser` и `P1_AUDIT_PORT=13118` для `audit:bundle`. Чужие процессы
останавливать не нужно. Сервер и проверка разрешённых запросов используют один порт.

Для браузера используются установленные Chromium/FFmpeg и read-only библиотеки
`.tools`. `scripts/with-temp.mjs` создаёт собственный `/tmp/codex-P1-*` и удаляет
его в finally. Проверки закрывают только свои временные серверы и браузеры.

Данные: `src/lab/fixtures/real/snapshot.json` — точная копия переданного владельцем
readonly снимка tenant demo 14.11.2026. `photos/` — 48 локальных WebP и индекс.
`model.json` — презентационная whitelist-модель без account_id, source_proof,
внутренних ссылок, удалённых photo_url, токенов, паролей и cookie. Только эта модель
и WebP входят в dist. Воспроизвести из корня репозитория:

```bash
python3 apps/platform/scripts/prepare-snapshot.py /путь/к/fixtures
```

Каталог: 73 товара после объединения одинакового кода; общие расходы не считаются
товарами. 40 задач сохраняют реальные сроки, роли и просрочку. Daily и товарные
продажи — после возвратов; суммы до возвратов хранятся отдельно. Финальная прибыль
остаётся null. Предварительные итоги P&L подписаны. Не восстанавливаются вымышленные
дневные ряды, полнота контента, масса или состав.

JSON загружается как статический same-origin asset; API не вызывается. Same-origin
credentials позволяют браузеру использовать пароль хостинга, но пароль и cookie
не задаются в коде и не входят в сборку. Скрипт audit:bundle проверяет это отдельной
локальной синтетической HTTP Basic auth сценой. Рабочих паролей для проверки не нужно.

Сборка — `dist`. Для размещения нужны HTTPS, пароль на уровне хостинга и SPA fallback
на `index.html`. Service worker кэширует статический снимок и посещаемый интерфейс,
API не кэшируется. Код не обращается к маркетплейсам. Действия, ИИ, расписания и
публикация остаются локальным просмотром / сухим прогоном, без серверных изменений.

Токены генерируются `generate:tokens`: neutral/accent 12 ступеней, OKLCH + sRGB,
независимые тёмные темы, `directions.tokens.css` для A/B. Линтер проверяет цветовые
литералы и 4-px spacing. Исключение dataviz — 2px графический разделитель каналов.
Inter Variable: собственный WOFF2, обычные формы кириллицы и отдельные tnum/cv11
у чисел. Шрифт и происхождение — `public/fonts/`; контрольная строка в `/lab`.

[Отчёт](../../docs/platform/reports/P1.md),
[альбом](../../docs/platform/reports/P1-images/README.md),
[концепция](../../docs/platform/design-concept.md).

API-контракт `src/api/schema.d.ts` сгенерирован из сохранённого OpenAPI, клиент
`src/api/client.ts` остаётся единственным будущим входом в API. Реальные auth/ACL,
SSE, AI и публикация — P2+. Старый web, .env, БД, systemd и public-demo не меняются.

Итерация 3: профиль хранит `accent` (green, blue, indigo, violet, pink, orange,
teal, graphite), `density` (compact, comfort, spacious) и `chartPatterns`.
В `/lab` доступна палитра с подписями, в шапке — A/B и три иконки плотности.
Для прямого сравнения поддерживаются `?accent=blue&density=spacious` вместе с
`direction` и `theme`. Смена происходит на месте за 200 мс; reduced-motion — 0.
`displayPrefs()` возвращает `{theme,density,accent}` для целевого контракта
`PUT /v3/me/prefs`; P1 сохраняет настройки только в localStorage и не вызывает API.
`chartPatterns`, направление, роль прототипа и состояние sidebar — локальные поля.
В доступной копии P0 схема ещё старая (`comfortable|compact`, без accent): при
интеграции понадобится синхронизация, она не заменяется вызовом боевого API.

```bash
pnpm --filter platform audit:accents # WCAG и ΔE теми же функциями dataviz
pnpm --filter platform exec node scripts/with-temp.mjs scripts/capture-iteration3.mjs
```

`capture-iteration3.mjs` снимает дополнительные матрицы акцентов и плотности,
профиль с розовым/оранжевым акцентом и настоящие страницы в трёх iframe рядом.
Коллажи 4320×1064 сохраняют полный исходный размер текста; сборка их не включает.
