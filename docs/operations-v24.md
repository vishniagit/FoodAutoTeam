# Ограниченные списки — v0.24

/tasks-page, /audit-page, /notifications-page, /catalog-page — additive endpoints со stable created_at DESC,id DESC cursor. Default25,max100, limit+1, noCOUNT для listpage. Tenant/actor/roles/permissions/normalizedfilters закреплены fingerprint; SQL ACL проверяется при каждом запросе. Cursor — unsigned opaque bookmark, не токен безопасности. Его изменение не даёт доступ за пределами текущих прав. created_at upper bound исключает обычные новые вставки; mutable filters/backdated records не обеспечивают repeatable snapshot.

Tasks используют общую task_visibility, server q/status/role/source и prefetch исполнителей одним tenant-запросом. Полный прежний формат сохранён без N+1. Catalog сохраняет финансовую редакцию. Notifications сохраняют прежнее различие admin/head. Legacy routes остаются для совместимости и отдельной последующей миграции всех потребителей.

Интерфейс задач и материалов претензий получает страницы, серверные фильтры и загрузку ещё. Смена пользователя/фильтра/revision очищает предыдущий cursor; поздние ответы отбрасываются. Версия выбранной претензии не подменяется незаметно; после изменения нужны обновление/повторный выбор.

Миграция dbe14c7c2a10 добавляет4secondaryindexes tenant_id,created_at,id на tasks/audit/notifications/skus. Индексы записаны в ORM metadata. Откат удаляет только индексы, не бизнес/аудит данные. Создание на больших productionтаблицах требует согласованного окна; локальная latency не сертифицирована.

53 проверки пагинации/API и проверка отката индексов покрывают границы страниц, дубликаты, организации, права, курсоры и исполнителей. Полная проверка: 1158 passed, 4 skipped; frontend — 42 теста, TypeScript, production build и ESLint без замечаний. PostgreSQL 17.11: 4 проверки, head → base → head и восстановление dump прошли. Проверенный SQLite backup: artifacts/backups/slimteam-v24-verified.db.

Production-сборка проверена в браузере: обзор загрузился, список задач догрузился с 25 до 26, фильтр ожидания оставил одну задачу; ошибок/предупреждений консоли нет. HTTP-проверка artifacts/production-csp-v24.json подтверждает серверные nonce для 9 script, новые nonce на новый запрос, no-store и отсутствие unsafe-eval; входящий клиентский nonce не используется. Это локальная проверка, не подтверждение развёртывания с HTTPS.
