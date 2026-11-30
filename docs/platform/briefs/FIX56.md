# FIX56 — довести выпуск 56 до зелёной ночной проверки (30.11.2026)

**База:** ветка `platform/FIX56` от `9962bd4d` (`platform/REL56` = OPT + PGT поверх прода `ae978fff`). Прочитай `docs/platform/reports/OPT.md` и `PGT.md`.

## Что случилось
Claude запустил на REL56 сам раннер ночной проверки — `pytest_databases` и `pytest_shards` из `scripts/platform_nightly.py`: два процесса, свои временные PostgreSQL. Скрипт — `~/tmp/rel56nightly.py`, журналы — `~/Foodautoteam-wt/OPT/artifacts/nw/r-amhl8474/` (читать можно).

1. **Через 54 минуты scope с `MemoryMax=8G` убит OOM.** Части дошли до 61 % и 92 %. В настоящую ночь будет то же: в юните `MemoryMax=8G`.
2. **Падения до остановки** (`pytest-*.jsonl`):

| Тест | Ошибка | На проде `ae978fff` |
|---|---|---|
| `tests/test_platform_v3_ms1.py::test_loss_reconciles_with_out_of_stock_days` | `'9765.65' == '9632.32'` | тоже падает |
| `tests/test_platform_v3_ms1.py::test_pulse_counts_finance_and_export` | то же | — |
| `tests/test_calc_settings_ms6.py::test_lost_revenue_window_and_sample` | `Decimal('9765.65') == Decimal('9632.32')` | тоже падает |
| `tests/test_card_audit_ms8.py::test_fix1_score_sort_checks_coverage_before_nominating_best_skus` | `checks() got an unexpected keyword argument 'summary_only'` | проходит — **регрессия OPT** |
| `tests/test_reports_v3.py::test_provider_only_costs_leave_unfiltered_grand_total_exact` | `TypeError: conversion from NoneType to Decimal is not supported` | проходит — **регрессия OPT, возможно настоящая ошибка в отчётах** |
| `tests/test_notification_inbox_postgres.py::test_native_every_kind_predicate_and_json_lookup_is_portable` | `assert 40 == 39` — вероятно, новый вид `system.health` из AUTO | — |
| `tests/test_group_chats_postgres.py::test_native_chat_migration_and_immutable_evidence` | `AssertionError` | — |
| `tests/test_lifecycle_b2b.py::test_native_postgres_early_schema_repair` | `AssertionError` | — |
| `tests/test_notification_inbox_migration.py::test_native_inbox_migration_and_empty_downgrade` | `AssertionError` | — |

Упущенная выручка падает и на проде: тесты, вероятно, зависят от даты (30.11 — конец месяца).

## Задача
1. **Каждое падение разобрать.** Ошибка кода — исправить код, с тестом. Ошибка теста — исправить тест и объяснить.
   - **Упущенная выручка:** проверить, не настоящая ли это ошибка расчёта на границе месяца или окна. Если ошибка — исправить расчёт.
   - **`reports_v3`:** найти, какое изменение OPT дало `None`, и исправить так, чтобы ответ совпадал с выпуском 55.
2. **Память раннера.** Каждая часть гоняется не одним процессом pytest, а пачками файлов. Например, новый процесс на каждые ~60 файлов или ~15 минут по таймингам. Память освобождается между пачками.
   - Сохранить всё, что есть: тайминги, результаты, лимит на тест, журналы, отчёт.
   - Измерить пик памяти scope, он должен уверенно помещаться в `MemoryMax=8G` юнита.
3. **Полный прогон тем же раннером** (как `~/tmp/rel56nightly.py`, в своей временной папке) — зелёный. В отчёт: время, пик памяти, число тестов.
4. **Дочистка** — убедиться, что раннер удаляет `artifacts/nightly-work/run-*` и временные кластеры даже при остановке сигналом. 29.11 остановленный запуск оставил 3,5 ГБ.

## Запреты
- Как в `docs/platform/briefs/README.md`: без сети, без `.env*`, без коммитов, без перезапуска юнитов, боевую базу не трогать.
- Не ослаблять тесты ради зелёного; каждое изменение ожидания объяснить.

**Память — жёстко:** на этом сервере прод. Одновременно не больше двух процессов pytest. Перед полным прогоном `free -g` — доступно не меньше 9 ГБ. С 02:15 до 02:30 UTC идёт бэкап базы — тяжёлое в это окно не запускать.

**Отчёт** `docs/platform/reports/FIX56.md`:
- таблица падений: причина и исправление;
- изменения раннера;
- результат полного прогона.
