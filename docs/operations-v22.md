# Frontend quality и восстановление — v0.22

Весь web-проект проходит ESLint с core-web-vitals/TypeScript, без отключения правил. Исправлены первоначальные 42 ошибки и 8 предупреждений: synchronous effects/impure clocks/async stale responses. Смена пользователя, объекта, фильтра и версии формы создаёт отдельную сессию интерфейса; поздние ответы не показывают предыдущие данные. Новые тесты покрывают CRM history, роли/приватные вложения, source changes, session revoke, асинхронную готовность PNG.

TypeScript приложения7.0.2 сохранён. ESLint использует отдельный tools/lint workspace с TypeScript6.0.3 — текущая совместимость parser. Пины/ограничения и официальные источники в tools/lint/README.md. pnpm peers check прошёл; optional native resolver используется без fallback postinstall.

На документах включена nonce CSP, server nonce заменяет любые клиентские security headers. Layout ждёт connection() и рендерится динамически: Next проставляет nonce на scripts. unsafe-eval доступен только development; scripts никогда не имеют unsafe-inline. Для React style attributes превью требуется style-src unsafe-inline. HSTS и trusted ingress/TLS ещё требуют выбранного HTTPS-окружения. Browser production smoke остаётся отдельной проверкой.

Service worker хранит только offline shell/icon. Он очищает только старые версии собственного кэша и не удаляет чужие кэши origin. Авторизованные страницы/API/изображения не сохраняются. VM-тесты не доказывают корпоративную установку PWA.

Synthetic PostgreSQL17.11 logical restore выполнен в отдельную новую DB: полные строки восьми таблиц, точный Decimal, head и6отказов append-only guards совпали. Temporary DB/ownedserver удалены/остановлены с проверкой identity. Evidence в postgres-restore-validation.md. Это не production backup/PITR/RPO/offsite-приёмка.

CI включает весь frontend lint/test и текущий эвристический repository secret scan. Локальные проверки не означают выполненный удалённый pipeline. Docker отсутствует в локальной среде; Dockerfiles проверены по путям и контрактам, образы/Compose не запускались.
