# PGT — тесты на PostgreSQL и надёжная ночная проверка (29.11.2026)

**База:** ветка `platform/PGT` от `ae978fff` (прод, выпуск 55).

Параллельно идёт OPT (ускорение экранов) — его файлы не трогать.
Твои файлы:
- `scripts/platform_nightly.py`, `scripts/platform_operations.py` (только ночная часть);
- `deploy/platform/slimteam-nightly-check.*`;
- `tests/**`, `conftest.py`;
- код — только там, где тест покажет настоящую ошибку.

## Откуда пакет
Первая ночная проверка 29.11 (`scripts/nightly-check.sh`) упала: полный pytest одним процессом с `TEST_DATABASE_URL` на временном PostgreSQL не уложился в 3 часа и был остановлен. В отчёт попали только первые строки вывода, журнал удалился вместе с временным каталогом.

Claude прогнал по одному все 65 файлов с `TEST_DATABASE_URL` на такой же временной базе (`postgres()` из `scripts/platform_nightly.py`, лимит 10 минут на файл). Результат:

| Файл | Итог |
|---|---|
| `tests/test_catalog_code_reservation.py` | **висит**, > 600 с; видел `SELECT waiting` — ожидание блокировки |
| `tests/test_core_field_provenance_migration.py` | 2 failed — `column "is_component" of relation "skus" does not exist` |
| `tests/test_design_revisions.py` | 1 failed — `NoReferencedTableError: assortment_launch_plans.decision_id → assortment_decisions` |
| `tests/test_order_payment_migration.py` | 2 errors |
| `tests/test_rule_config.py` | 1 failed |
| `tests/test_sales_signals_postgres.py` | 2 errors — `Only a literal-loopback PostgreSQL test URL with control database postgres and no query overrides is supported`; ночная база на Unix-сокете |
| `tests/test_sqlite_postgres_transfer.py` | 3 errors |
| `tests/test_supplier_sku_conditions_postgres.py` | 2 failed — `NoReferencedTableError: assortment_launch_plans.dossier_id → development_dossiers` |
| `tests/test_v32_migration.py`, `tests/test_v35_migration.py` | по 1 failed |

Остальные файлы прошли. Журналы — `~/tmp/pghang/*.log`, их можно читать. Скрипт сканирования — `~/tmp/pghang.py`.

Эти тесты раньше никто не запускал с PostgreSQL: все прогоны шли без `TEST_DATABASE_URL`.

## Задача
1. **Зависание `test_catalog_code_reservation.py` на PostgreSQL.** Найти, что ждёт блокировку: тест держит транзакцию или резервирование кода действительно может взаимоблокироваться на проде.
   - Если это ошибка кода — тест, который её воспроизводит без зависания (с `lock_timeout`), и исправление.
   - Если ошибка теста — исправить тест.
   - Объяснить в отчёте.
2. **Падения на PostgreSQL** — каждое разобрать: ошибка кода, устаревшая фикстура, неполная `metadata.create_all` или требование к виду адреса базы.
   - Цель — все 65 файлов зелёные на временной базе, как в ночной проверке: Unix-сокет, без TCP.
   - Требования «только loopback» привести к виду, который принимает и сокет временной базы, сохранив защиту от боевой.
3. **Изоляция.** Ночная проверка гонит все файлы в одну базу. Проверить, что порядок файлов не влияет: тест, оставляющий данные, должен работать в своей базе или схеме, или чистить за собой.
4. **Ночная проверка — сделать надёжной:**
   - **Лимит на тест** — свой плагин в `tests/conftest.py` через `signal.alarm`, по умолчанию 300 с, переопределяется маркером. Зависший тест падает с понятным сообщением и трассировкой, прогон идёт дальше. `pytest-timeout` не установлен, сети нет.
   - **Pytest двумя процессами** по файлам — делить по времени файлов из прошлого прогона, иначе по алфавиту через один. У каждого своя временная база на своём порту или сокете, свой `--basetemp`.
   - **Отчёт:** список упавших тестов (id), по каждому — первая строка ошибки; последние 40 строк вывода. Полный журнал pytest сохранять в `artifacts/nightly/<время>-pytest.log` (ротация 14 дней).
   - **Лимиты:** общий таймаут pytest 4 ч, `TimeoutStartSec=5h`, `MemoryMax=8G` в юните.
   - **Расписание** в `deploy/platform/slimteam-nightly-check.timer`: `21:30 UTC` (00:30 МСК). На сервере Claude уже так переставил; 04:45 UTC — начало рабочего дня в Москве.
   - `docs/platform/OPERATIONS.md` обновить.
5. **Проверить** полный прогон так, как его делает ночная проверка: два процесса, временный PostgreSQL. Итог — зелёный, время — в отчёт.

## Запреты
- Как в `docs/platform/briefs/README.md`: без сети, без `.env*`, без коммитов, без перезапуска юнитов, боевую базу не трогать.
- Не ослаблять тесты ради зелёного: каждое изменение ожидания объяснить в отчёте.

**Память — жёстко:** на этом сервере прод, и параллельно работает OPT. Не больше двух процессов pytest одновременно, считая фоновые. Перед тяжёлыми прогонами `free -g` — доступно не меньше 6 ГБ, иначе подождать.

**Отчёт** `docs/platform/reports/PGT.md`:
- таблица по каждому файлу: причина и исправление;
- зависание;
- время полного прогона;
- что изменено в ночной проверке.
