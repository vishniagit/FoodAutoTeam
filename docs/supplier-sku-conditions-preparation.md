# Подготовка 54: условия поставщика для конкретного SKU

Источники:14.1/13.2 и согласованный `supplier-sku-conditions-contract.md`. Это независимый, неподключённый модуль: `ConditionBase` не входит в shared Base/env/main. Explicit DDL находится вне Alembic versions; live данные, существующие планирование/заказы/реестр поставщиков не изменяются.

Две таблицы: `supplier_sku_conditions` — CAS текущей связи tenant/SKU/supplier; `supplier_sku_condition_history` — неизменяемая цепочка редакций, actor hash, UUID/request hash, snapshot и predecessor hash. Уникальны tenant-пара, tenant/binding/version и tenant/UUID. Частичный unique index обеспечивает не более одного действующего основного поставщика для SKU. Финансовых цен, общих MOQ/lead/pack, source contract terms/source text/quote costs в выборках и DTO нет.

Чтение: catalog.read и suppliers.read либо procurement.read. Запись: suppliers.write и фактическая роль buyer/head/admin. PM с suppliers.write не получает право менять эту операционную связь автоматически. Назначения: primary/reserve/unassigned; состояния active/suspended. Неизвестные lead_days/MOQ/pack_units — null; явно введённый lead_days=0 отличается от отсутствия. Это ручное основание, не корпоративно принятая RACI, договорное одобрение или проверенная ERP-приоритетность.

## API без автоматического действия

Префикс `/supplier-sku-conditions`.

| Метод/путь | Ответ/назначение |
| --- | --- |
| GET `?sku_id&supplier_id&assignment&state&limit=25&cursor` | Metadata page,25 default/max100; id, versions, nullable operational fields, date, tenant-qualified page-only SKU/supplier labels; без условий/source/history JSON. |
| GET `/pair/{sku_id}/{supplier_id}` | `{sku:{id,code,name,version,status},supplier:{id,name,version,status},binding:null|exact,configured,may_write,supplier_defaults_used:false}`. |
| GET `/bindings/{id}` | Exact current conditions+source/ref/date and `source_current`; tail and predecessor integrity verified, no financial sources. |
| GET `/bindings/{id}/history?limit=25&cursor` | Metadata-only history `{id,binding_id,sku_id,supplier_id,version,action,created_at,immutable:true,integrity_checked:false}`. |
| GET `/history/{id}` | Hash-verified immutable snapshot/currentness; selected/predecessor checked,16KiB SQL cap before JSON transfer. |
| GET `/reference/{contract\|quote}/{id}?sku_id&supplier_id` | `{kind,id,version|null,source_hash,basis,legal_approval:false}`; only registered identity binding, no prices/source text/terms. |
| PUT `/pair/{sku_id}/{supplier_id}` | Immutable receipt+unchanged flag; never changes actual SKU/supplier conditions or creates purchase order. |

PUT body:

```text
version: strict integer >=0 (0 for new pair)
sku_version, supplier_version: strict integer >=1
assignment: primary | reserve | unassigned
state: active | suspended
lead_days: null | strict integer 0..365
moq, pack_units: null | strict integer 1..10000000
conditions: explicit manual text <=2000
source_ref: plain human reference3..200, no credential URLs/tokens
effective_on: ISOdate2000..UTCtoday
reference_kind/id/hash: all absent or exact contract/quote binding
reference_version: required only for contract; quote has no version
replace_primary: null | {binding_id, version} explicitly identified old primary
idempotency_key: UUID
```

No unknown extra fields. On unknown response caller must retain the same UUID/body. Replay validates tenant/rights/hash before return and shows frozen original `source_current:false` if parents/current relationship changed; no new version is fabricated. Confirmed response requires exact current+history reread before another authored change.

## Primary replacement and source consistency

Writer acquires actual version-conditional SKU write lock, then acquires sorted supplier IDs and any contract/quote reference with PostgreSQL NOWAIT. Existing domains use both Supplier→SKU and SKU→Supplier, plus Contract→Supplier; no globally compatible blocking order is claimed. This module never waits inversely while owning SKU. Only PostgreSQL55P03 becomes explicit409 busy and rolls back the entire attempt; other database errors are propagated. No UUID/history/primary demotion remains after busy rejection. SQLite write lease and SKU serialization preserve atomic assignments. Parent source fields remain frozen through capture. Parent versions do not increment. Archived SKU/blocked supplier cannot receive a new designation.

Assigning a new active primary while another exists requires its exact ID/version. Old binding atomically becomes reserve with its own next immutable history; target receives its own immutable history linked to the replacement receipt. No implicit overwrite or two-request gap. A failed target history write rolls back the old primary demotion too. Demotion preserves old manually captured conditions/parent versions; it does not silently refresh or revalidate old commercial terms.

Contract references check tenant, selected supplier, exact registered version and identity hash. Quote references additionally check selected SKU; the quote has no CAS version, so only minimal identity hash is recorded. This does not verify legal execution, quote price/currentness, legal acceptance, or external supplier data. Parent/reference changes make an old binding stale without rewriting history.

Explicit DDL protects history UPDATE/DELETE for SQLite/PostgreSQL and refuses populated downgrade before any table drop. It adds no old columns and touches only these two new tables. Current/history string/JSON sources are bounded; large/invalid history is rejected rather than silently truncated.

## Current evidence

30 focused isolated SQLite/API tests passed: ten-role matrix, tenant/UUID/CAS, unknown vs0, explicit two-history primary replacement/rollback, contract/quote binding/no financial projections, metadata SQL exclusion,25-page history, corrupted replay cap, predecessor integrity, DB partial unique constraint, source-writer serialization, explicit-template empty roundtrip/immutable guards/populated downgrade. Ruff clean. Initial fixture lacked required SKU.stock and had inconsistent fake as_of; fixture corrected before final checks. Отдельно actual native PostgreSQL:3 passed1.92s — explicit template metadata/SQL guards/populated downgrade, два конкурентных назначения основного дают200/409 и одну active-primary, independent SKU/Supplier writer55P03 до capture, postcommit stale UUID replay. Собственные схемы удалены; общий сервер не изменён. Общий release/mounted planning/worker/frontend пока не заявлен.


## Неподключённый UI-контракт

`SupplierSKUConditionsWorkspace({user,notify?})`, новый CSS module, отдельные tests. Shared SKU/supplier pickers25/exact выбираются явно; исходные версии не обновляются молча. Empty optional numerical inputs становятся null, явно введённый срок0 сохраняется0. Настоящие общие lead/MOQ supplier option не копируются в условия. Назначение и state для новой пары не выбираются автоматически.

Первичная загрузка exactpair затем list25+history25+отдельно filteredactive-primary. Это позволяет показать прежнего основного даже если он вне первой страницы обычного списка. История и ручная редакция доступны только после полного успешного чтения. Смена основного подтверждается отдельным checkbox с прежним ID/version; тело фиксирует обе редакции. Optional зарегистрированная ссылка проверяется explicit GET againstSKU/supplier, с contractversion/quoteidentityhash; наличие ссылки не означает юридическое/ценовое подтверждение.

Unknown PUT удерживает ту же пару/версии/UUID/body: никакой reread не разблокирует новую запись, допустим только идентичный retry. Confirmed write блокирует повтор и требует успешного reread всех источников. Ошибка422 оставляет текст редактируемым;409 требует перечитать. Mutable roles/permissions, новая User reference, новый selectedSKU/sourceversion, request generation, unmount и reference lookup lifetime fence late state/notify. Никаких fullcatalog/fullsupplier calls, implicitfirstselection, nestedforms, automated businessfacts или externalwrites.

15 focused UI tests pass; globalTS и scopedESLint проходят. Основные доказательства: unknownUUID/read-lock, partial refresh aftercommit, roles/read-only, same-stack singlePUT, mutable/new identity races, source versions/CAS, primary offpage explicitreplacement, null vs0, reference manualvalidation/late identity, immutable exactbinding/stale notice/paging/literalHTML. Общий mounted release/build/production UI proof не заявлен.

## Повторная проверка перед интеграцией54

Общий backend53:2880passed/195skipped/1failure — старый metadata test54 вернул0 вместо1; причина из оригинального краткого traceback не доказана. После заморозки текущего исходника тот же тест проходит отдельно и с полной коллекцией3161 других deselected, весь модуль30PASS. Общая коллекция началась до поздних самостоятельных правок54; версия fixture в памяти могла отличаться от файла на момент traceback. Это гипотеза, не объявление runtimebug/flaky/исправленной причины. Добавлены created_at/as_of и обе clock diagnostics при повторном падении; failedfull сохраняется исторически.

Реальная PG lock inversion устранена ограниченными NOWAIT source locks.5actual native tests PASS3.37s, включая реальные supply.order_create и contracts.edit, остановленные после своего первого lock. Новый54 получает409busy и fullrollback, старые writers завершаются без40P01; не расходуется UUID/не снимается прежний primary, повтор с тем же UUID после known rejection работает. Старый SKUfirst helper не объявляется глобально совместимым порядком.30SQLitePASS2.50s/Ruffclean. Подготовительные fixtures/metadata comparison теперь используют ровно2таблицы и остаются корректными после будущего sharedBase alias; alias/env/head пока не менялись.
