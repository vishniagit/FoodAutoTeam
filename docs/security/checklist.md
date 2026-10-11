# Проверка безопасности: фактическое состояние

Срез кода на 6 октября 2026. Это внутренний список evidence и незавершённых
проверок, а не сертификация, юридическое заключение или подтверждение ASVS.
«Реализовано» означает наличие конкретного механизма; эксплуатационная проверка
реального окружения указывается отдельно.

| Контроль | Состояние | Evidence и ограничения |
|---|---|---|
| Права и организация | Реализовано | `apps/api/security.py` require/actor + tenant predicates в доменах; тесты ролей/tenant. Требуется независимый полный review всех маршрутов, прямых SQL и новых ролей. PostgreSQL RLS пока не внедрён. |
| Bearer OIDC | Реализовано; реальная приёмка ожидает | `verified_claims`: RS256, issuer/audience, exp/sub/iat через JWKS; callback PKCE S256, state cookie, nonce и совпадение subject. `tests/test_oidc.py` локальные fixtures. Ваш Keycloak, ротация ключей и сбои IdP не проверены в реальном окружении. |
| Cookie sessions | Реализовано | Хэши случайных токенов в БД, HttpOnly/SameSite strict, короткая OIDC сессия до 900 секунд, revoke/logout и active employee check. `tests/test_sessions.py`. Secure управляется конфигурацией; Compose принудительно включает его и выключает demo. TLS termination ещё требует серверной проверки. |
| CSRF/source | Реализовано | Для unsafe cookie requests actor требует разрешённый Origin; demo login отдельно проверяет Origin. `security.py`, `main.py`, `tests/test_api.py`. Reverse proxy и фактические HTTPS origin должны пройти приёмку. |
| Неизменяемый audit | Реализовано и проверено на PostgreSQL | `database.install_audit_triggers` + `tests/test_postgres.py`: UPDATE/DELETE запрещены append-only trigger. Права DB service user, отдельное защищённое хранение и alert review ещё нужны. |
| RFQ/quality evidence | Реализовано и проверено на PostgreSQL | v20head f6425bd54394: direct SQL UPDATE/DELETE блокируются для rfq_events и quality_expiry_milestones. `scripts/check_postgres_roundtrip.py` подтвердил четыре отказа в свежей synthetic schema и сохранение исходных строк. Это не защита от DB administrator с правом изменения схемы. |
| Локальные AI данные | Реализовано в локальном протоколе | Классификация public/internal/pd, внешние adapters выключены, runtime input/output не сохраняются, public-only bounded memory cache, allowlist числа/строгая схема. `services/ai_gateway.py`, focused tests. Это не проверка реального провайдера или полноценной очистки ПДн. |
| Knowledge ACL | Реализовано | Проверка организации/ролей при поиске и выдаче section citation; append-only версии. `domains/knowledge.py`, `tests/test_knowledge.py`. Retrieval lexical; внешние embeddings не подключены. |
| Cache/browser headers | Проверено локально; серверная приёмка ожидает | API no-store/nosniff, web nosniff/Referrer-Policy/X-Frame-Options; PWA кэширует только offline shell. Nonce CSP и динамический SSR реализованы; production-проверка v24 подтвердила свежие nonce девяти script tags, no-store, отсутствие unsafe-eval и игнорирование подставленного входящего nonce (artifacts/production-csp-v24.json). Inline styles разрешены для React. HSTS, TLS и фактический reverse proxy проверяются на выбранном сервере. |
| Request rate limits | Подключено и проверено локально | `services/request_limits.py` и `tests/test_request_limits.py`: fixed windows, thread-safe, bounded keys/heap, только expired eviction, отказ новым ключам при capacity, retry-after. Middleware и verified-actor wiring подключены; tests/test_http_platform.py подтвердили HTTP 429/Retry-After/recovery, tenant isolation и ignored forwarded headers. |
| Proxy trust | Реализован безопасный локальный default | Limiter не принимает forwarded headers; dev/Docker entrypoints запускают Uvicorn с --no-proxy-headers. --no-access-log отключает raw access URLs, включая query OIDC callback. Доверенные proxy hops/CIDR, Uvicorn/ingress и защита source-IP spoofing должны быть явно заданы и проверены в серверной конфигурации. |
| Межпроцессные лимиты/DoS | Ожидает реализации | Текущий limiter только process-local; несколько API workers имеют независимые счётчики. Shared Redis/ingress limiter, load test и operational capacity policy не внедрены. |
| Техническая retention | Реализовано вручную | v19: только finished WorkerCycle, disabled default, frozen preview ≤1000, policy/plan CAS, tenant, idempotency, audit counts. Audit/outbox/business records не удаляются. Автоматический purge и согласованные сроки реальных бизнес-данных не внедрены. |
| Secrets в deployment | Частично реализовано | `.env`/`.tools` исключены из Git; `.env.example` references, Compose требует password; реальные токены интеграций не подключены. Secret manager, rotation и prod credentials review ожидают. |
| Repository secret scan | Эвристический инструмент | `scripts/scan_repository_secrets.py` проверяет известные shapes без вывода значений. Это не доказательство отсутствия секретов и не полный исторический scan. Скрипт подключён в CI; remote job не запускался. Независимый проверенный scanner ещё предстоит выбрать/подключить. |
| Зависимости/CI | Частично реализовано | Lockfiles, Ruff/mypy/tests/typecheck/build в `.github/workflows/ci.yaml`. Remote CI не запускался этой сессией; SCA/SAST, pinned action commit SHAs и независимый supply-chain review ещё нужны. |
| Backups и восстановление | Локальные SQLite и synthetic PostgreSQL restore проверены | V26 проверенный SQLite backup без сброса; logical pg_dump/pg_restore PostgreSQL 17.11 в отдельную временную DB сверил 13 таблиц, Decimal и 12 запретов изменения evidence (docs/postgres-v26-validation.md). PostgreSQL PITR, encrypted offsite backup, RPO/RTO и disaster recovery drill пока не подтверждены. |
| Production мониторинг/UAT | Ожидает реализации | Локальная диагностика worker/queue существует. Реальная инфраструктура metrics/alerts, доступы, нагрузка, go/no-go и приёмка команды ещё не проведены. |

## Подключённый интерфейс limiter

Lifespan создаёт `RequestLimiter(config_from_env(os.environ))` один раз на процесс.
Unauthenticated login/OIDC/public/health должны получать `.peer(scope,
request.client.host)` до тяжёлой обработки, не адрес из forwarded headers.
После успешной `actor` проверки применять `.authenticated(verified_actor)`.
Содержание Authorization/JWT нельзя декодировать без подписи для выбора ключа.
Роли head/admin, cookie и bearer не освобождаются от соответствующего лимита.
Категорию маршрута выбирает сервер, а не параметр клиента. При запрете вернуть
HTTP429 с целым `Retry-After`; limiter не формирует HTTP response сам.

По умолчанию enabled=true, max_keys=10000, authenticated600/min, login30/min,
public1200/min, health120/min. На authenticated запросе предполагаются оба
ограничения: общий peer bucket до аутентификации и tenant+actor после её успешной
проверки. Пользователи за одним proxy/NAT разделяют peer bucket; без явно
настроенного доверенного proxy нельзя подставлять forwarded IP. Значения задаются env `REQUEST_LIMITS_ENABLED`,
`REQUEST_LIMITS_MAX_KEYS`, `REQUEST_LIMIT_<SCOPE>_REQUESTS` и
`REQUEST_LIMIT_<SCOPE>_WINDOW_SECONDS`. Поддерживаются requests1..10000,
window1..3600сек, keys1..100000. Некорректная конфигурация вызывает ошибку, не
отключает защиту. `DEMO_MODE` не меняет лимиты; disable только explicit=false.
Fixed window допускает всплеск около границы двух окон; это заявленное ограничение.
Отсутствующий peer попадает в общий bounded ключ; высокое число новых адресов
может отказать новым легитимным клиентам при capacity, сохраняя активные счётчики.

## CI secret scan

Локально: `.venv/Scripts/python.exe scripts/scan_repository_secrets.py`.
Шаг `python scripts/scan_repository_secrets.py` уже подключён перед
build/test; hosted workflow ещё не запускался. При finding инструмент печатает только
путь, строку и класс; literal value не выводится. Проверить результат вручную,
при реальном секрете отозвать/заменить его и проверить историю отдельно. Следующий
scanner следует выбирать из проверенного upstream, фиксируя версию/checksum,
без добавления случайного binary/package в рабочую среду.
