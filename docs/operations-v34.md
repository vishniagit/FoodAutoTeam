# Условный риск переноса поставки — v0.34

Срез 2026-10-06: API/footer0.34, head `81d642b8f2a1` применён, drift0/OpenAPI экспортированы. UI, отдельный PostgreSQL и readonly production smoke проверены. **Общий backend-v34 завершился1786passed/70skipped/7failed; нового full green пока нет.** Исторические schema-comparison tests исправлены test-only и целевой повтор прошёл55passed/57PGskipped. SQLite backup подтверждён отдельно.

## Условная модель по текущим источникам

Для явно выбранного заказа сравниваются исходная и более поздняя ожидаемая даты на горизонте 1–84 дня. Спрос рассчитывается текущей seasonal model из зарегистрированных фактов и затем замораживается при фиксации; это не отдельно выбранный сохранённый ForecastDecision. Приход моделируется в начале business day, затем вычитается дневной спрос. Decimal-значения сохраняются строками. Исходный/поздний расчёт показывают остатки, первый дефицит и неудовлетворённый прогноз; этот прогноз не является подтверждёнными заказами, задолженностью или фактическими будущими продажами.

Доступный запас — зарегистрированный внутренний snapshot, не подтверждение физического пересчёта или остатков маркетплейса. Учитываются только явно подтверждённые ожидаемые приходы; дубли того же целевого заказа, неподтверждённые и выходящие за горизонт приходы исключаются и показаны счётчиками. Будущие сроки годности и резервы не моделируются. Недостаточная/устаревшая история, неподдерживаемая дата/количество и несогласованный запас дают insufficient_data с причиной, а не подставленный ноль.

Пределы источников:500 incoming/5000 receipts, спрос 50000 строк/2 MiB. При превышении источник считается неполным, available/remaining metadata в таком preview могут бытьnull и показываются неизвестными. Минимальные варианты заказа используют SQL-агрегат количества приёмок; частичный capped source не выдаётся за общий остаток. Финансовые поля/API cost не загружаются для расчёта риска.

## Ручное свидетельство и существующий перенос

Readonly POSTpreview требует procurement.read и точную версию заказа. Он не меняет дату, запас, заказ или свидетельства. Отдельный POSTrecord требует procurement.write, повторно проверяет версию, business date и точный preview hash, затем сохраняет immutable source/result с source dedup. Запреты изменения свидетельства действуют на SQLite/PostgreSQL; аудит содержит идентификаторы/state, не финансовые источники. Для мутаций сериализуется Order→SKU→Calendar; SQLite использует write guard до чтения источников.

При более позднем reschedule в существующем процессе заказа свидетельство сохраняется в той же транзакции с новой датой/задачей/событием: ошибка не оставляет частичный перенос. Это не внешняя запись, платеж или выполнение поставки. Новый SupplyRiskWorkspace кнопки переноса не содержит. Старые допустимые reschedule за границами поддерживаемых дат дают insufficient evidence; отдельный новый preview разрешает 2000..2100 и более позднюю дату.

## UI и исторические источники

Явный поиск/выбор заказа по 25, без автоматического первого выбора; offpage selection сохраняется. Есть версия заказа, ручные дата/горизонт, отдельный расчёт, явная фиксация и история по 25 с отдельным GETdetail. Search располагается вне формы сценария и не создаёт запись. При смене User-reference/прав/ресурса поздние GET/POST/notify не переходят в новую сессию. Изменение параметров снимает старый preview; сетевой TypeError оставляет точные параметры повторной фиксации, серверный конфликт требует нового preview.

Historical current_sources показан отдельно: соответствуют текущим сохранённым данным / изменились или неполны / не проверены. Эти подписи не подменяют frozen historical values. Часовой пояс берётся из основания snapshot; неизвестный timezone не подменяется предположением. Произвольный source_snapshot или денежные поля UI не перечисляет.

## Подтверждённые проверки и ещё ожидаемые

**Full backend-v34:1786passed/70skipped/7failed,623.87s** (session81568). Семь старых v25/26/27/28/29/30/v32 tests сравнивали current Base с историческими схемами, где будущая supply-risk table/indexes отсутствовали. Исправлены только knownfuture metadata filters в8 test-файлах; targeted55passed/57PGskipped. Productionhead/drift0 оставались корректны. Целевой повтор не превращает исходный full в green; новый общий результат ожидается отдельно.

Frontend final **292 passed /34 files**, TypeScript/build PASS, ESLint115 files0 ошибок/0 предупреждений, Ruffall PASS. Первый frontend run имел 292PASS плюс 1 unhandled error из rootfixture безas_of; исправлен fixture, следующий run чистый. Own14focused component tests входят в общий набор и отдельно не суммируются.

Actual PostgreSQL **9 passed** concurrency/migration. Head→base→head с 12 immutable records прошёл. Native dump/restore подтвердил 23 таблицы/26rejects immutable UPDATE/DELETE; exact Decimal проверен. [JSONreport](../artifacts/backups/postgres-test-c1849fdaf87c4e60b796cd0438b99bf0.json) statuspassed/stageverified; обе UUID-базы удалены с провереннымOID с первой попытки. Dump255269bytes, SHA256 `ee21cb2a0ecf657290d1f19f7864c6e5918a80c8279f59385b07d996acc76eab`; owned PostgreSQL PID12312 остановлен, logs/data сохранены. Это синтетический logical restore, не production backup/PITR/offsite/RPO/RTO.

Readonly production [supply-risk-v34-production.jpg](../artifacts/supply-risk-v34-production.jpg) сохранён, просмотрен и принят: ST001 expectedOct19→Oct22,horizon84, недостаточное покрытие явно, финансовых сведений нет, свидетельство не сохранено, business writes 0/console errors 0. Первоначальный CUA datefill не коммитил React-state; корректный native AX setValue решил ввод, приложения ради этого не меняли. Smoke подтверждает empty-source flow, не точность риска на реальной компании или UAT всех ролей.

Рабочий dev восстановлен на 3000; локальные API/worker обслуживают собственную demo SQLite. No business fixture writes ради proof. SQLite backup `artifacts/backups/slimteam-v34-verified.db` создан01:58:32UTC(04:58MSK), integrity_check=ok. SHA256 `269ce5168c6bf6d15ae2d7ccee626d367512f12e49c08baea0e7c4ce575e8b35` повторно сверена. Head81d642b8f2a1;26Task/7SKU/66Audit/528WorkerCycle, supply-risk evidence0/forecast0/sales0/price-economics0. [Report](../artifacts/backups/slimteam-v34-verified.db.report.json) сохранён. Audit+1 относительноv33 вызван штатным worker `sla.alerts_created`01:43UTC, а не readonly smoke. Backup подтверждает сохранение данных, не наличие реальных forecast sources.

Новый full green следует добавлять после завершения, без замены исторических ошибок.

## Границы и следующий этап

Внешних учётных интеграций, платежей, физических остатков, будущих резервов/годности и реального подтверждённого спроса нет. Без source coverage нельзя объявить отсутствие риска. Полный 13.3 и 22 исходных блока не приняты компанией. Следующаяv35 принимается только по собственным проверкам; v34 не подтверждает её функции; внешние интеграции оставлены последними.
