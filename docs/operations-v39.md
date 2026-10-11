# v0.39 · проверенный локальный этап · 2026-10-06

Подключены реестр поставщиков, история коммерческих предложений и Markdown-выгрузка ролевого UAT. API/footer0.39; схема остаётся `5f19a642b830`, миграций нет. Следующий scoped forecast v41 разрабатывается отдельно и не входит в эти результаты. Полный backend **2008 passed/90 skipped/921.21s** принадлежит v38, а не v39.

`/supplier-directory-page` и `/supplier-quotes-page`: 25 записей, максимум100, cursor/filter/search; labels и агрегаты ограничены выбранной страницей. Качество поставщика рассчитано по зарегистрированным актам, не внешней проверке. При отсутствии/некорректности оснований процент неизвестен; последнее время означает изменение акта, не физическую приёмку. Quotes сохраняют прежнее право suppliers.read, ручной курс и расчёт TCO. Изоляция tenant применяется к поставщику, заказу, акту и товару. Старые unbounded API остаются для совместимости.

Новый SupplierDirectoryWorkspace сохраняет прежние создание поставщика, смену этапа с CAS, RFQ-предпросмотр и регистрацию КП. Выбор товара и поставщика явный, формы поиска не вложены в форму сохранения. Заблокированного поставщика разрешено выбрать только для исторического КП; это не разрешает закупку. При неопределённом исходе POST интерфейс требует проверить историю перед ручным повтором: прежние create API не получили новую гарантию идемпотентности.

Исправлена точность Decimal в новом и прежнем списках КП: допустимые максимальные цена/курс/количество превышали стандартные28 значащих цифр и могли вызвать500. Общий локальный context80 сохраняет HALF_EVEN и точные строковые результаты; глобальный Decimal context не изменяется. Предельный TCO подтверждён API на изолированном PostgreSQL.

UAT: `/process-uat/plans/{identity}/markdown` выгружает frozen план и полные проверенные цепочки свидетельств, при текущих правах роли/finance и tenant. Лимит1000 свидетельств/2MiB, превышение отклоняется без усечения. Экранированы Markdown/HTML/URL-like входы; неизвестные/устаревшие основания и demo-пометки сохраняются. `company_accepted=false`, экономия времени неизвестна. Интерфейс готовит файл только по нажатию, ограничивает поток байтов и MIME, отменяет старые запросы и отзывает Blob при смене плана/пользователя. Реальные UAT-записи в live не создавались.

Проверки:

- Backend subset **72 passed/2 PostgreSQL skipped/45.03s**: новый directory/quotes/export/precision и прежние связанные workflows. После этой collection добавлен отдельный native maxima test.
- Следующий смешанный SQLite/PostgreSQL subset **24 passed/35.46s**, в том числе **3 фактически нативных PostgreSQL теста**: directory aggregate/search, quotes labels/privacy, максимальные допустимые суммы через API. Не следует называть все24 теста нативными. Одно прежнее предупреждение Starlette/httpx.
- Полный frontend **513 passed/53 файла/19.95s**, старт06:18:54. TypeScript PASS; ESLint142 файлов,0 ошибок/0 предупреждений; production build PASS.
- Ruff apps/api/scripts PASS; heuristic secret scan0 findings; readonly coverage107 source IDs/107 document rows. Alembic drift0/OpenAPI экспорт. Roundtrip/restore не запускались заново для39; предыдущие результаты остаются историческими.

Readonly browser proof на production bundle39: supplier-directory, supplier-quotes, quote-form (save disabled до выбора, nested forms0), designer editor с exact SKU/version и готовым предпросмотром; console errors[]. Screenshots в `artifacts/*v39-production.jpg`. Проверялись GET; live бизнес-объекты не изменялись. Открытие demo-сессий добавляет технические записи сессии/аудита.

UAT browser proof отдельно на существующей **синтетической копии** `.tools/ui-fixtures/slimteam-v36-ui.db`: план5 сценариев,1 not_checked/4 missing, company acceptance false, подготовка Markdown GET200 и Blob-link с download `process-uat-buyer-v1.md`. Screenshot `artifacts/process-uat-export-v39-fixture.jpg`. Нажатие ссылки не дало подтверждённого события download за15s во встроенном браузере; запись файла средствами браузера не объявляется проверенной. Серверный UTF8/MIME/content и клиентские ограничения покрыты отдельными тестами. Копия не используется как свидетельство приёмки компании.

Backup `artifacts/backups/slimteam-v39-verified.db`: integrity ok, **2026-10-06T03:25:30.103748UTC**, SHA256 `88e805160b16734530e9560b04753d80c802e9741bd7bfb59936d42ccf87e2be`;26 tasks/7 SKU/68 audit/831 worker cycles, process maps/UAT plans/evidence0. Собственные production helpers остановлены; dev3000/API8765/worker восстановлены. Внешние интеграции и корпоративная приёмка остаются впереди.
