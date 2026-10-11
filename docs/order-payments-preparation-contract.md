# Подготовка v51: внутренний график оплат заказа

Статус: подготовлен внутренний контур, модели зарегистрированы в shared Base/env; actual additive revision `c951fc015250` после `c950eb904140`. Подключение main/UI и применение live выполняет root; отдельный общий release proof ещё не заявлен. Источник требований: 11.4/13.3. Новые файлы: `order_payment_models.py`, `services/order_payments.py`, `domains/order_payments.py`, `tests/test_order_payments.py`, explicit DDL template `scripts/migration_templates/order_payments.py` вне versions.

## Значение состояний и права

`draft` — вручную предложенные условия; `ready` — финансист явно подтвердил готовность **внутреннего** плана; `cancelled` — план исключён из будущего календаря. Ни одно состояние не означает банковскую авторизацию, УКЭП, совершённый перевод или принятие компанией. Утверждение PurchaseOrder остаётся существующим доменным процессом; новый контур не меняет approval policy/порог заказа и не создаёт фиктивные решения от других ролей.

- Чтение планов/истории: `finance.read` либо buyer + `procurement.read`, согласно существующему доступу buyer к суммам заказа. Logistician не видит денежные обязательства.
- Условия: `procurement.order.write` либо `finance.write` при разрешённом чтении. Это отдельное внутреннее действие, не выдающее финансисту глобальный procurement.order.write.
- Confirm/cancel/manual payment: `finance.write` при разрешённом чтении. Readonly analyst не получает право записи.
- Весь календарь CashEntry и любые явно заявленные связи с CashEntry: **finance.read**. Проверка права до поиска CashEntry и до replay. Buyer не может удалить прежнюю финансовую связь; точные read-проекции buyer исключают cash IDs/hashes/currentness и finance-event source references.

При будущем добавлении реального исполнения необходим отдельный approved gate/контракт, запись в change log, проверка текущих правил, секретов и банковского источника. Этот prep не разрешает внешнюю запись и не подменяет юридическую подпись.

## Модели и транзакция

`PaymentBase=Base` содержит три новые таблицы; prep fixtures создают только эти три, без create_all/drop_all shared metadata:

1. `order_payment_plans`: одна запись tenant/order, CAS `version`, frozen order version/hash, статус, сумма в integer cents, ручные source_ref/source_note, head hash.
2. `order_payment_stages`: 1–20 текущих этапов с устойчивыми authored stage_id, датой/суммой, optional declared CashEntry ID + source hash. Unique tenant/cash_entry_id исключает использование одной ручной строки как той же обязанности в нескольких планах.
3. `order_payment_evidence`: append-only sequence/action/immutable snapshot, previous/fingerprint/request hashes, UUID per tenant; partial payment cents/date/stage отдельными колонками. Денежный факт всегда `manually_reported_unverified_payment`, а не банковское подтверждение.

Суммы хранятся integer cents, лимит999999999999999999 копеек. Авторские суммы принимаются точными decimal strings; floats/bools/nonfinite/subcent отвергаются. Текущие unit_cost/CashEntry — существующие Numeric источники приложения, не новая гарантия банковской точности SQLite. Полный график равен quantity×зарегистрированной unit_cost. Уже оплаченный stage нельзя удалить или уменьшить ниже фактов.

Все новые записи сначала берут no-op CAS lease/row lock PurchaseOrder, сохраняя его version/updated_at. Lock order: Order → отсортированные CashEntry → текущий план/этапы. На PostgreSQL конкурентный source writer сериализуется по той же строке; SQLite получает write lease до чтения. Правила записи: текущий source Order должен быть approved/in_transit/received. Смена order version/hash делает старый график устаревшим; для новых оплат требуется обновить условия и снова подтвердить готовность. Исторические факты не удаляются.

UUID replay проверяется до текущего source CAS и повторно после lock: тот же actor/order/action/body возвращает исходное свидетельство даже после изменения заказа; текущие права перепроверяются, `source_current` не выдаёт старый replay за новый актуальный план. Другой payload/key конфликтует. Новое основание сверяет текущий plan/paid totals с последним hash-verified immutable snapshot. Service не commit; router commit/rollback всей операции, включая stages/evidence. Не меняет Order, CashEntry, ledger, LotCost, задачи или внешние системы.

Шаблон DDL содержит явные columns/indexes/uniques, ORM и SQLite/PostgreSQL UPDATE/DELETE guards для evidence. Populated downgrade отказывает до удаления таблиц. Нет actual revision/parent, пока root не разрешит интеграцию.

## Literal API

Prefix `/order-payments`; все ответы `Cache-Control: no-store`.

| Метод | Путь | Контракт |
|---|---|---|
| GET | `/orders/{order_id}` | exact tenant context: order_id/order_version/status/total/currency/configured/plan/null, may_propose/may_confirm, payment_authorization:false |
| GET | `/plans?limit=25&cursor&status` | bounded metadata id/order_id/order_version/version/status/total/dates, стандартный page bookmark; max100 |
| GET | `/plans/{id}` | exact текущий план, stages с amount/paid/remaining/state, source_current и ручные источники |
| GET | `/plans/{id}/history?limit=25&cursor` | metadata-only SQL: id/sequence/action/order_version/payment metadata/date; без snapshot/actor/source refs, integrity_checked:false |
| GET | `/evidence/{id}` | exact hash-verified bounded immutable snapshot, source_current и immutable:true; snapshot JSON SQL CASE≤32KiB до декодирования |
| PUT | `/orders/{order_id}/terms` | base + authored stages1..20 |
| POST | `/orders/{order_id}/confirm` | base; draft→ready, только internal readiness |
| POST | `/orders/{order_id}/cancel` | base; отмена будущего плана, факты сохранены |
| POST | `/orders/{order_id}/payments` | base + stage_id/amount/paid_on, не выше остатка; future paid_on запрещён |
| GET | `/cash-options?limit=25&cursor&q` | finance.read only; planned negative CashEntry options25, source_hash без выдуманной версии |
| GET | `/cash-options/{id}` | exact tenant finance-only source: id/day/label/amount/source_hash/manual/has_version:false |
| GET | `/calendar?start=YYYY-MM-DD&opening=decimal-string` | finance-only readonly13 недель; start Monday, optional opening (unknown по умолчанию), movement/balance/gap/details/warnings |

Base body: `{version:StrictInt>=0,order_version:StrictInt>=1,idempotency_key:UUID,source_ref:plain3..200,source_note:3..500}`. Stage: `{stage_id:1..60 finite ASCII code,label:3..200,due_on:ISOdate2000..2100,amount:exact decimal string,cash_entry_id?:string|null,cash_source_hash?:64hex|null}` (ID/hash обязательны парой). Payment: `{stage_id,amount:positive exact decimal string,paid_on:past/current ISOdate}`. Unknown extras запрещены. Mutation response flat `{id,plan_id,sequence,action,order_version,snapshot,frozen_plan(точные денежные строки),payment|null,created_at,immutable,source_current,bank_execution:false,payment_authorization:false,unchanged}`.

## Проекция ДДС без двойного учёта по догадке

Календарь включает существующие manual **planned**, не actual CashEntry и только оставшиеся обязательства current ready plans. Зарегистрированные частичные оплаты уменьшают будущий stage; их банковская истинность не подтверждена и actual payments в движение не включаются.

Необязательная CashEntry связь автором означает «эта плановая строка уже описывает весь этап»: tenant/id + выбранный source_hash с повторной проверкой под блокировкой, точное совпадение даты и отрицательной полной суммы этапа, actual:false. У CashEntry нет CAS версии, поэтому хранится **source hash**, а не выдуманная version. При текущем declared hash manual gross строка исключается, вместо неё учитывается remaining stage (после partial payment). При изменении связи основание unknown/stale; полная balance/gap не выдаётся. Неизменённые CashEntry не редактируются. Непривязанные ручные строки могут дублировать обязательство — предупреждение остаётся явным.

Лимиты:1000 ready plans/20000 stages/10000 payment facts/10000 manual cash rows, tails≤2MiB total и≤32KiB каждый. Fixed SQL batch count, без N+1 по каждому плану. Превышение/нарушение integrity —409, не молчаливая обрезка. Без opening balance balance/gap=null, missing reason. При stale source balance/gap=null, movement включает только явно описанные доступные части и имеет source_warnings; `complete:false`. Read projection — текущие источники, без гарантии самого нового значения на commit; пока не заявлен отдельный REPEATABLE READ API.

## Фактические проверки на текущем этапе

- 37 focused SQLite/API tests: role/tenant/privacy-before-SQL, exact cents, source/plan CAS, replay after source change, partial/overpayment/future fact, rollback, no Order/CashEntry mutation, cash-options25/exact source hash binding, cash privacy/redaction, calendar batch/NULL/caps, explicit-template guards и downgrade; independent SQLite competing writer.
- Actual migration SQLite+PostgreSQL:15 passed,1 SQLite-specific skip. Проверены exact metadata, empty parent/head roundtrip, UPDATE/DELETE rejection с rollback, populated downgrade refusal для всех3таблиц, PostgreSQL independent Order/CashEntry writer lock55P03 before snapshot, postcommit mutation/stale replay и injected payment evidence rollback.
- Первоначальный native runner использовал неверное имя пользователя postgres; исправлен runner на slimteam_test. Ошибка подключения не являлась схемной или прикладной неисправностью.
- Новый frontend пока отдельный:18 focused cases, scoped ESLint/TS проходят; bounded25 order/exact/payment-history/cash-options, explicit author stages, same UUID retry, mutable/new-user scope fences, confirmed write→full plan/history reread, finance-only manual13-week calendar. Общий v51 release/build/live proof не заявлен.

Worker/банк/внешняя подпись не подключены. Общий full v50 не следует считать проверкой последующих source changes51.
