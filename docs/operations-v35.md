# Расширенный каталог и ручная история качества — v0.35

Срез 2026-10-06: API/footer0.35, head `94b783d52a10` применён, drift0/OpenAPI экспортированы. Full backend **1843 passed/79skipped700.62s**, mounted frontend **322 passed/37 files** подтверждены. TS/lint1220/0/build05:10/Ruff прошли;122lint включает 2unmounted EmployeePickerfiles подготовки. ActualPG/restore, readonly production reproof05:11 и SQLitebackup подтверждены отдельно. История failed full-v34 не переписывается.

## Пять листов расширенного XLSX

Явный набор 1–500 SKU/версий даёт товары, зарегистрированные связи, прямые компоненты комплектов, текущие пищевые сведения и основание снимка. Общий предел 5000 исходных строк/5 МиБ; длинные/недопустимые XML значения или превышенный бюджет блокируют файл, а не выдаются за полный источник. Денежные числа и EAN записываются literal-text cells, без формул/hyperlinks/external relationships; контейнер ZIP_STORED. Это ручная выгрузка внутренних сведений, не 1 С-специфичный обмен, внешняя сверка, юридическая валидация пищи или печатный макет.

catalog.read требуется для preview/download. `include_cost:false` по умолчанию; explicittrue разрешён строго finance.read, catalog.write недостаточно. Без optin поле cost исключено из SQL проекции. Старый `/catalog-export` остаётся со своим прежним контрактом/правами; ограничения новой расширенной функции не выдаются за изменение прежнего экспорта.

Stateless preview не сохраняет историю или бизнес-строки. Read-only PostgreSQL REPEATABLE READ либо явный SQLite transaction собирает SKU/links/BOM/food в согласованный snapshot. Прямой childSKU проверяется в tenant отдельно: foreign/missing child блокирует экспорт, не исчезает через inner join. Рекурсивный BOM не разворачивается. Preview показывает counts/versions/limits/hash, не полные строки или финансовые значения. Timestamp помечает текущий read и исключён из стабильного hash.

Download повторно читает источники и проверяет точные выбранные SKUversions/previewhash. Изменение SKU, direct component, food или linkfacts даёт 409; права проверяются заново. Ответ XLSX no-store/nosniff, имя `slimteam-catalog-extended.xlsx`. Это воспроизводимый read snapshot, не гарантия самых новых значений к моменту доставки файла.

## UI выбора и загрузки

PagedCatalogPicker загружает 25 товаров, без полного /catalog и без автоматического первого выбора. Кандидат отдельно добавляется в многотоварный набор; обновлённая версия кандидата не заменяет версию в наборе молча. Набор и selected lookup сохраняются вне страницы поиска; сам набор показывается по 25. Search расположился вне exportwrite операций и не создаёт preview/download.

Финансовый checkbox виден только finance.read, defaultfalse. Изменение выбора/версии/флага снимает старый preview/ссылку. Подготовка файла требует явной кнопки; затем появляется ручная ссылка, без автоматического click. Размер/MIME проверены до createObjectURL; URLrevoke после click, изменения, user/permission switch или unmount. Latepreview/response/blob не создают ссылку новой сессии. TypeError network может повторить точное frozen тело; обычный серверный конфликт требует нового preview.

## Ручные срезы качества

Новый CatalogQualitySnapshot — immutable aggregate point, ручной capture; background scheduling/autofill истории отсутствуют. Preview/history/weeks требуют quality.read, capture дополнительно catalog.write. Point считает неархивные SKU и подтверждённое наличие обязательных связей по системам (`onec`+выбранные каналы); подтверждённая система не доказывает регистрацию каждого кабинета/внешнюю сверку. Процент полноты касается этих связей. Unknown flags маркировки/ветконтроля дают отдельную группу замечаний, не юридическое заключение.

Defects импорта группируются отдельно по kind/state/effective owner. Owner — текущая роль связанной tenantTask, иначе storeddefectowner; персональные исполнители/финансовые источники не выводятся. Группы замечаний не суммируются в выдуманную оценку качества, taskcount не заменяет importcount.

Источники bounded:5000 SKU/50000confirmed links/5000 policies/10000 import defects. Cap или invalidstructural input дают insufficient_data/null неизвестные значения, не нули. PostgreSQL MVCC RR/read-only preview и SQLite явный BEGIN (captureBEGINIMMEDIATE) согласуют один transaction snapshot. Он не гарантированно последним на момент commit: concurrent новые изменения после начала снимка не превращают старые значения в самыми новыми. Sources/hash/businessdate проверяются в собственной capture transaction, record append-only и deduplicated.

Historypage25; weeks12 берёт последний сохранённый point каждой недели с Mondaybusiness-timezone. Отсутствующая неделя неизвестна, currentweek partial отмечена; нет средних/автоматическихнулей. Delta точно в percentagepoints толькопри совместимой basis/cohort/timezone и complete values. Изменение состава SKU/каналов/основания/часового пояса снимает сравнение. Исторические значения не переписываются; изменение метрики не доказывает эффект команды.

## Уже подтверждённые проверки

Полный frontend **322 passed/37 files в 05:00:38**, TypeScript/build PASS, ESLint120 files0errors/0warnings/Ruffall PASS. Quality12/ExtendedExport16/Home20 относятся к общему набору и отдельно не прибавляются. Own export tests проверяют реальные boundedpicker страницы/offpageversions, nofullcatalog/searchPOST, financeguard, previewsource409, поздние User/response/blob, resourcebounds/revoke и explicitdownload.

Backend targeted **55 passed/8 skips** — смешанный пересекающийся набор. Другой combined **59 passed/1 PG skip** включает extendedruntime18/pureexport18/weeklypure23; эти проверки пересекаются и не суммируются в full. Pure writer tests, а не UI, проверяют literal/formula-like текст и структуру XLSX. Итоговые full/PG/restore/smoke основания приведены ниже, эти focused-наборы к ним не прибавляются.

## Итог общего прогона и предел collection

Full backend session93953: **1843 passed/79skipped700.62s (11:40)**. Collection прошла до новых 44employee-pure/32UAT-pure файлов подготовки; они не входят в 1843 и не доказывают подключение следующего этапа.

Mountedfullfrontend **322 passed/37 files** завершён 05:00:38. После readonly proof root добавил CSS-onlyanchorfont/colorinherit, JS не менялся. Финальные TS/lint122files0/0/build05:10 PASS;122 включает 2unmounted EmployeePicker файла подготовки. Отдельные 13picker-focused прошли, не прибавляются к 322. Это не full следующего этапа.

Full-v34 **1786 passed/70 skipped/7failed623.87s** остался исходным failedrun. Test-only historicalschema futurefilters repair55 passed/57 PGskip не объявлялся полным green. Новый зелёный v35 подтвердил текущий collected набор после ремонта; [история v34](operations-v34.md) не переименована.

## Actual PostgreSQL и logical restore

Отдельно **140 passed/3skipped121.19s** — historical8+migration35+extendedruntime. Три skips относятся только SQLite-dialect cases(v32locking/v35MVCC/concurrent); PostgreSQL RRread-only/exportMVCC/concurrentdedup выполнены. Количество не прибавляется к общему SQLitebackend и не означает подтверждение всех иных окружений.

Head94→base→head с 13immutable tables PASS. Native syntheticrestore подтвердил 24 таблицы/28immutable UPDATE/DELETErejects, exactDecimal verified. [JSONreport](../artifacts/backups/postgres-test-3c339709c44e40caae32ec345e852010.json) statuspassed/stageverified; dump259367 bytes, SHA256 `7b311a140ad10e5c146155db90d395b06cca38dbb84fb9128b17c6c492bfabc7`. SourceDROP first try получил SQLSTATE57014/30s; bounded60s retry сверил тот же OID и удалил базу со second try. Destinationtry1 успешен; обе UUID-базы удалены. OwnedPGPID20784 остановлен, logs/data сохранены. Это logical syntheticbackup/restore, не production/WAL/PITR/offsite/RPO/RTO.

## Readonly production и файл

Qualityproof:7 SKU/0complete/0.0%, missingweeksnull, manualsave отсутствовал, console errors 0. [catalog-quality-v35-production.jpg](../artifacts/catalog-quality-v35-production.jpg) просмотрен и принят. Нулевой процент здесь — реально отсутствие confirmedSYSTEMlinks, не утверждение качества пищи/реального каталога компании.

ExtendedST001:1product/0 links/0directBOM/1food/2 source rows,include_costfalse. Binary подготовлен, ссылка показана; business writes 0/console errors 0. Первоначальный `catalog-extended-v35-production.jpg` сохранён как исторический артефакт. После CSS-only полировки readonly reproof05:11 вновь подготовилссылку без actualclick; [catalog-extended-v35-polished.jpg](../artifacts/catalog-extended-v35-polished.jpg) просмотрен/принят/noerrors на final build05:10.

Первоначальная CUA попытка ожидать download event неподдержана(10s); нативное событие/путь browser сохранения не подтверждены. Отдельно тот же зарегистрированный readonly runtime создал [catalog-extended-v35-readonly.xlsx](../artifacts/catalog-extended-v35-readonly.xlsx),11684 bytes. Независимый XML осмотр подтвердил 5 листы:Товары/Связи/Комплекты/Пищевые сведения/Основание,0formula nodes, отсутствующую колонкуСебестоимость. Это proof локально созданного файла, не свидетельство browser download path или ERPintegration. Реальные источники компании не добавлялись ради smoke.

## SQLitebackup

`artifacts/backups/slimteam-v35-verified.db` создан 02:13:58UTC(05:13MSK), integrity_check=ok; SHA256 `210f9c9ad8677588c9616862326765df5fe6a6b4029e9a797d57912e2761e393` повторно сверена. [Report](../artifacts/backups/slimteam-v35-verified.db.report.json) сохранён. Head94b783d52a10;26 Task/7 SKU/66 Audit/577 WorkerCycle,qualitysnapshot0/supplyrisk0/sales0. Backup проверяетсохранение данных/схемы, не содержимое реальной недели/срезов компании. Readonlypreview бизнес-свидетельства не создавал.

## Остаток

04.5/07.5 остаются частично реализованными: нет автоматического ERP обмена/полного 1 Сформата, внешней идентификации и покрытия кабинетов, юридической/пищевых фактов компании приёмки, автоматического capture качества или измеренного эффекта компании. Все 22 блока остаются вобъёме и не приняты полностью. Никаких следующих версий или production readiness этим промежуточным этапом не заявляется; внешние интеграции последними.
