# Подключение внутреннего слоя54–57

2026-10-06. API0.57.0, PWA0.57, рабочая схемаc957f267b8b0. Миграции
c953be237470→c954cf348580→c955d0459690→c956e156a7a0→c957f267b8b0
применены к прежней базе без сброса. Alembic check: дрейф отсутствует.

## Подключённые функции

- Основной/резервный поставщик для конкретного SKU, явные неизвестные MOQ/упаковка/срок,
  версии источников и история. Из-за двух разных legacy lock orders Supplier/Contract
  блокируются NOWAIT: занятость даёт409 и полный rollback. Две native проверки используют
  реальные supply.order_create и contracts.edit, а не только искусственные locks.
- Версии ручного маппинга финансовых статей, выбранные редакции отчётов и сохраняемая
  интерпретация. Копейки и знаки сохраняются, пропорциональное распределение ограничено
  общим бюджетом10000 долей до разворачивания. Старый P&L не переписывается.
- Ручные вопросы/диалоги, внутренний ответ, явный SLA или unknown, неизменяемые сообщения
  и история. Known email/телефоны заменяются; неизвестные ФИО/адреса могут остаться.
  Отправки на площадку нет. Текущее состояние сверяется с подтверждённым head истории.
- Ручные планы отгрузок, склады/слоты без автоматических допущений, частичные отправка
  и приёмка, финальный разрыв количества с атомарной внутренней задачей. Остаток SKU
  не изменяется; это не подтверждение площадки и не финансовый ущерб.

## Проверки и ограничения результата

Frontend:1002 passed/80 файлов/33.20s, production build PASS, ESLint190/0/0.
Мобильная проверка выявила overflow399 при clientWidth375 в grid отгрузок. Исправлены
минимальные ширины четырёх новых workspace; повторный build PASS. После исправления
scrollWidth=clientWidth для всех четырёх экранов (375 либо390 в зависимости от scrollbar).
Браузер: GET-only, поля и источники выбираются явно, console error/warn отсутствуют.
Временная вкладка28 закрыта, viewport восстановлен, dev3000/API/worker восстановлены.

PostgreSQL17.11: полный base/head roundtrip57 PASS,35 таблиц истории запрещают прямые
UPDATE/DELETE. Dump/restore совпал по67 таблицам,72 mutation rejections.
Отчёт: artifacts/backups/postgres-test-c500977606784fe38ac9502499222e26.json;
dump415488 bytes; SHA25640eb09cfb234c7c85eda8bfee3e2eb23bcb42bf76e45ce49dfd6945d7f024010.
Синтетические источники включают распределённые10.01/-0.03 RUB, scrubbed вопрос и
внутренний ответ, план10/отправлено10/принято8 final с внутренней задачей. Реальные
данные компании не подставлялись в проверочную базу.

Mounted HTTP:4 passed/5.24s. Первая версия root-фикстур ошибочно предполагала supplier
в базовом demo и плоский shape exactshipment; исправлены явный synthetic supplier
и контрактный plan wrapper. Целевые51–53 migrations:30 passed/1 SQLite-only skip.
Actual55:31 targeted SQLite/native; actual56:17 targeted SQLite/native;54+57:
56 SQLite/API и8 native. Прогоны пересекаются; их числа не суммировать.

Полный backend53:2880 passed/195 skipped/1 failed/1630.74s. Падение независимой54
metadata/history не воспроизвелось на замороженном текущем коде; часть independent
файлов менялась во время того прогона. Это не чистый общий результат.
Первый общий backend57 остановлен после22% и двухF. Read-only аудит нашёл пропущенные
future-table bounds исторического core50/rule49 proof; добавлены ровно10 новых таблиц
в исторические исключения, оригинальные утверждения сохранены. После исправления
125 targeted passed/2 skipped/50.36s. Новый чистый полный результат ещё требуется.
При следующем общем прогоне замораживать все уже collected файлы, включая prep.

## Сохранение и дальнейшие модули

Backup before57: artifacts/backups/slimteam-before-v57-20261006.db, integrityok,
SHA256de805368cc806196cd7a8ceed84ce43e0ae6f9ddcdd03e1a7441a3a0ecc64344.
Backup57: artifacts/backups/slimteam-v57-20261006.db, integrityok,
SHA2560cf35f1a0bc834d27bcaaf358ad4d6b2e4ddcfb91f25443d03dcb41249a8899b.
На момент backup:26 Task/7SKU/70Audit/1428WorkerCycle, все10 новых таблиц пусты.
Штатный worker после обновления сообщил2 alerts; автоматические уведомления не
объявляются неизменными. Новые бизнес-записи в рабочей базе для браузерного proof не создавались.

58personal delivery,59automatic capture и60access policies готовятся отдельно и ещё
не входят в live-схему/worker/центральную security. Известная58 continuation ошибка
выявлена native тестом и исправлена отдельно; до подключения нужны peer review/UI/DDLproof.
Интеграции и корпоративная приёмка остаются последующими этапами.

Скриншоты: artifacts/supplier-conditions-v57-production.jpg и mobile.jpg,
finance-mapping-v57-production.jpg и mobile.jpg, buyer-conversations-v57-production.jpg
и mobile.jpg, shipment-plans-v57-production.jpg и mobile.jpg. Desktop capture предшествует
последней CSS-правке; итоговая мобильная проверка сделана после её сборки.
