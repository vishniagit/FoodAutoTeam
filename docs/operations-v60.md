# Внутренний этап 58–60: подключение и проверка завершены

2026-10-06. Рабочая версия 0.60, live schema `c960258aebe0`.
Внутренний этап завершён локально. Корпоративная приёмка и внешние подключения остаются отдельными задачами.
Исторический промежуточный этап: [operations-v58-in-progress](operations-v58-in-progress.md).

## Подключено

- 58: персональная внутренняя доставка, API/UI и отдельный worker stage. Доставка
  означает локальную очередь; внешние сообщения не отправляются.
- 59: выключенные по умолчанию политики автоматических ролевых/месячных снимков,
  явный role-profile действующих permissions и сохранённый календарь, immutable
  capture/configuration history, отдельный worker stage и UI. No backfill;
  отсутствие human surveys не заменяется вымышленными ответами.
- 60: central cookie/bearer access с повторной проверкой свежей политики на запросе;
  brand/category scopes трёх catalog GET. Неподдерживаемые restricted routes
  закрыты; row-scope поддержка всех бизнес-доменов не заявляется.
- PII: `POST /pii-lifecycle/preview` и `PIILifecycleWorkspace({user})`, только
  metadata-only перечень доступных связей. Не удаляет, не сохраняет политику и не
  подтверждает полный граф копий/анонимность. См. [PII контракт](pii-lifecycle-gap-contract.md).
- Overview: шесть внутренних shortcuts, без внешних интеграций.

## Полученные доказательства

Native PostgreSQL base/head roundtrip: 39 неизменяемых историй PASS.
Native logical restore: 77 таблиц и 80 запретов UPDATE/DELETE PASS; отчёт
`artifacts/backups/postgres-test-cca0f0ef082f48cebda9a2c1e946add3.json`.
Это синтетические базы и отдельные схемы, не восстановление реальной компании.

Backend targeted cohort: 45 PASS; PII targeted: 27 PASS с native membership,
tenant/ACL before SQL, caps и исключением финансовых задач для caller без
finance.read. PII UI: 15 PASS; TypeScript/scoped ESLint PASS.

Общий frontend: **1069 PASS / 84 файла**, 78.19s. TypeScript и ESLint199/0/0 PASS.
Production build PASS (compile13.4s); браузер подтвердил новые overview shortcuts,
актуальный экран access policy, PII404 и успешный read-only CRM preview1customer/
1deal/1activity/1task. Mobile390: пустой и заполненный PII экран без горизонтального
скролла (client375/scroll375 для заполненного результата). Consoleerrors/warnings0.
Рабочий localhost3000 перезапущен и оставлен на обзоре. Screenshot:
`artifacts/workspace-v60-live-final.jpg`, `artifacts/pii-lifecycle-v60-final-mobile.jpg`.

Первый sequential backend99476 остановлен после обнаружения design-read fixture
clock mismatch: пагинация заморожена на12UTC, созданный объект использовал actualnow.
Исправлен только created_at тестовых данных; добавлена проверка исключения future row.
Полная collection **3446 nodes** проверена тремя процессами. Все модули
распределены без пересечений; PostgreSQL-модули в одном процессе, отдельные basetemp,
логи и JUnit. Исходная группа0:934PASS/7skip,1672.29s; группа1:1251PASS/2fail,
1239.63s; группа2:1251PASS/1fail,769.76s. Все три падения — clock fixtures:
CashEntry.created_at и Notification.updated_at использовали actualnow при frozenAT.
Рабочая логика и защиты API не изменялись. После завершения соответствующих
независимых процессов исправлены даты фикстур и добавлены проверки future rows;
полностью повторены order_payments37PASS/3.82s и personal_delivery31PASS/4.01s.

Итог по уникальным nodeIDs: **3439PASS/7skip/0fail/0error**, покрытие3446/3446.
Это проверка всей разделённой collection с повтором исправленных модулей,
а не один непрерывный sequentialPASS. Сверка проверила точное совпадение nodeIDs
трёх JUnit с исходным manifest и всех заменяемых кейсов с повторными отчётами.
Первичные failed reports сохранены; итог:
`artifacts/tests/backend-973c3a8c964c47db9d77b844ed4952d3/final-verified-result.json`.
Manifest и исходные result/JUnit находятся рядом. OpenAPI0.60 обновлён;
финальный Ruff по всему проекту PASS.

Обзор на desktop1280 также проверен:5 доступных head shortcuts,
clientWidth1265==scrollWidth1265. Screenshot:
`artifacts/workspace-v60-final-desktop.jpg`. Временный viewport сброшен.

Итоговая копия `artifacts/backups/slimteam-v60-final-20261006.db`: integrityok,
2026-10-06T17:49:24.985887Z, SHA256
`ffe7bf0a7b7de83b6548ace16c086b5c6aeb2931ab39992a1e8934c20c841ae2`.
Проверенное восстановление:26tasks/7skus/78audit.

## Практические ограничения

Внешние WB/Ozon/1С/Bitrix/AI/мессенджеры не подключались этим этапом; интеграции
остаются последним этапом. Реальные политики обработки/хранения, инфраструктура,
NER-корпус и пользовательская приёмка требуют отдельных входов. 98% полноты
детекции и удаление PII не заявляются; маскирование/скрытие не равно уничтожению
plaintext в immutable истории или backup.
