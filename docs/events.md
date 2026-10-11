# События локальной итерации

| Событие | Источник | Получатель внутреннего уведомления |
|---|---|---|
| sku.created | CSV создание SKU | product_manager |
| sku.linked | ручное подтверждение связи | Пока только outbox; downstream mapping впереди |
| finance.report_loaded | импорт нового/исправленного отчёта | finance |
| payout.mismatch | ручная сверка | finance |
| purchase_order.created | новый заказ | Задача руководителю создаётся в той же бизнес-транзакции |
| supply.delayed | перенос планового срока | buyer |
| receipt.created | приёмка | buyer |
| review.negative_received | отзыв rating<4 | marketplace_manager |

Worker читает до 100 событий, доставляет и маркирует в одной транзакции. Сериализуется advisory lock в PostgreSQL, в SQLite действует write lock. Повторные события одного типа/объекта/роли в rolling window 10 минут агрегируются. Уже обработанное событие не обрабатывается повторно.

Старые v0.2 действия (каталог UI, задачи/согласования, stock scheduler) пока не переведены на общий outbox: они напрямую создают аудит/уведомления. «Одна шина для всех процессов» ещё не выполнено. Redis Streams, idempotent consumer registry, retry/dead letter и распределённый subscriber scaling — следующий инфраструктурный слой.
