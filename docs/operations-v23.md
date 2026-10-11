# Обзор роли и границы загрузок — v0.23

/role-dashboard использует общую SQL-политику видимости /tasks, SQL-агрегаты и8ближайших действий. 4task snapshotcards +до2карточек по актуальным readpermissions. Финансы доступны только finance.read, считаются существующим build_pnl за7явных business dates. Отсутствие записей, неразнесённый реестр, отсутствующая себестоимость и превышение10000строк возвращают null+reason. Измеренный0 отличается от отсутствующего источника. Текущая completed count не выдаётся за историю времени завершения. as_of расчёта и дата изменения источника разделены; внешняя свежесть/сопоставимые trends не доказаны.

Главный экран показывает эти карточки и действия, без выдуманной ссылки в BI. Единый фильтр задач применяется на БД; lookup исполнителя tenant-scoped. SQL-count не означает гарантированное время ответа на production объёме.

API получает bounded raw body до JSON parsing, включая chunked bodies. Default12MiB сохраняет существующий8MiBPNG+base64. API_MAX_REQUEST_BYTES1024..32MiB, ошибочная конфигурация останавливает запуск; oversized413/no-store, неверный Content-Length400, missing limit503. Запрос буферизуется до предела; ingress timeout/concurrency/protection для реального сервера ещё требуют настройки. Это не shared DoS limiter.

Неверные не-ASCII PNG base64 и ошибочные/oversized CSV возвращают422 без частичных изменений. Поддержаны легитимные quoted delimiters и multiline CSV. Domain/body tests подтверждают отсутствие business commits при отказе.

Focused: dashboard17, bodylimit12, upload7. Полный интеграционный v0.24 прогон выполняется после подключения пагинации и индексов.
