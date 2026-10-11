# Данные и границы текущего хранения

Логические слои уже различаются, физические PostgreSQL-схемы raw/stg/core/mart/ops ещё не созданы. SQLite поддерживает только текущую общую схему. Переезд должен сохранить миграции и все tenant-ограничения.

| Слой | Текущие таблицы | Ограничения |
|---|---|---|
| Raw | import_batches.payload + source_snapshots.payload/hash/revision | Только нормализованный финансовый вход и CSV; не ответы настоящих API. Демо bootstrap — отдельный synthetic источник |
| Staging | finance_lines, sales_days | Подтверждение происхождения cost/tariffs и нормализаторы площадок ещё нужны |
| Core | skus, product_links/policies, bundle_components, suppliers/quotes, purchase_orders/receipts, ideas, content_cards, reviews, quality_documents, cash_entries, approvals/tasks | Проверка связанных идентификаторов вместе с tenant, внутренние версии/CAS; физические FK/RLS и field owners впереди |
| Mart | API `/ledger/pnl`, `/ledger/cash`, `/sales/monitor`, `/master-data/quality` | Расчёт на чтении, нет материализации/Metabase; stale и неполные входы явно показываются |
| Ops | integration_accounts, outbox_events, notifications, audit, OIDC sessions | Ссылки на секреты; нет секрет-хранилища/API call logs/real sync jobs. Local HTTP hook готов, но реальные адаптеры не подключены |

Финансовые импорты заменяют текущие строки одного ключа источника. Исторические payload остаются в SourceSnapshot. Уникальный hash защищает от копии того же снимка. Повторный переход к старому содержимому увеличивает revision импорта, использует уже сохранённый исходный snapshot; отдельные версии materialized расчётов пока не хранятся.

Каждое новое подключение должно добавить: официально проверенный метод, schema fixture, raw hook с политикой хранения, typed normalization, business key, checkpoint в одной транзакции со страницей, quality checks и freshness. Наличие `secret_ref` ещё не означает возможность прочитать реальный секрет.
