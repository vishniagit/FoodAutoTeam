# PostgreSQL: проверка схемы v0.30

2026-10-06: revision `9bc721a4ef30`, предыдущая `b32749dc15af`.
Добавлены sales_signal_policies и immutable sales_signal_evaluations.
Политики выключены по умолчанию. Конфигурация использует CAS, worker технический
last_scan_attempt_at не меняет config version или source hash. SQL UPDATE/DELETE
evaluations запрещены на SQLite/PG; downgrade защищает обе заполненные таблицы.
Составные индексы соответствуют bounded history и oldest-attempt-first worker.

Использован новый owned PostgreSQL17.11 PID5020 на 127.0.0.1:55432;
UUID-схемы и новые synthetic UUID-базы. Production API/DB этот PG-прогон не менял.
Регистрацию/live SQLite apply отдельно выполнил владелец проекта.

- 108 migration/history tests v25–v30, restore safety checks12 и existing PG4 прошли.
- Все restore helper tests33 (checks12 + safety21) прошли отдельно.
- Два отдельных real PG tests подтвердили two-worker dedup/прогресс и rollback
  ошибочной политики при сохранении другой организации. Вместе с 19 API tests
  и helper safety21 этот дополнительный запуск дал42 PASS.
- PG выявил date=VARCHAR в lookup бизнес-даты; исправлен bind Python date.
  SQLite и PG regression после исправления прошли; ошибка не скрыта.
- Полный disposable base/head roundtrip и UPDATE/DELETE proof10 таблиц прошли.
- Ruff прошёл. Не заявляем нагрузочный SLA или приёмку корпоративных данных.

Synthetic logical dump/restore сравнил20 таблиц, Decimal, JSON и binary evidence;
после restore22 прямых UPDATE/DELETE audit/evidence отвергнуты. Новый bounded
cleanup retry реально проверен: source attempt1 cancelled SQLSTATE57014 после30с,
attempt2 с60с и повторной проверкой исходного OID77453 успешно удалил DB.
Restore DB OID77454 удалена первой попыткой. Все попытки сохранены в report,
обе UUID-базы удалены; owned PG PID5020 штатно остановлен.

Артефакты:

- `artifacts/backups/postgres-test-d5bc7593ec4a4e24ae4472ce5eadd8e0.json`
- `artifacts/backups/postgres-test-d5bc7593ec4a4e24ae4472ce5eadd8e0.dump`,244543 байт.
- SHA-256: `e62351e777a291fab7cb833c27b21d60e68490ff5a3b1c74c60ccc08ae3322f6`.

Сигналы основаны на вручную зарегистрированных дневных наблюдениях, не проверенных
кабинетах/кампаниях. Покрытие использует зарегистрированный SKU.stock и фактически
наблюдавшиеся даты, без нулевого заполнения пропусков. Политика не применяет
цены/ставки и не подтверждает физический запас, сезонность или платное хранение.
Создание и автоматическое закрытие касаются только внутренних signal tasks;
closed_task_ids сохранены в immutable evidence и audit. Денежные значения в
истории фильтруются по текущим правам. Production PITR/WAL/offsite/RPO/RTO не проверены.
