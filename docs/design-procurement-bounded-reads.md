# Bounded procurement read foundation (unmounted)

Additive GET endpoints preserve legacy writes and schema. All require `procurement.read`:

- `/purchase-orders-page`: limit25 (max100), cursor, literal q<=120, status, sku_id, supplier_id.
- `/inventory/lots-page`: same paging, q, sku_id, order_id, state usable/expired/quarantined/depleted.
- `/inventory/issues-page`: same paging, q, sku_id. Allocations JSON, actor and purpose are not selected.
- `/procurement-read/orders/{id}`, `/lots/{id}`, `/issues/{id}`: explicit tenant-qualified detail. Issue detail alone loads allocations, rejects >1000 or >2MiB; no partial chain.

Page shape uses existing `items,next_cursor,has_more,limit,as_of,consistency,cursor_signed`. Order is created_at DESC/id DESC, not FEFO or due-date priority. Unsigned bookmarks bind actor/tenant/effective permission/filter fingerprint; tenant predicates remain authoritative. The created-at upper bound is not MVCC repeatable-read: statuses, labels, balances can change. Expiry-filter bookmarks reject reuse after the UTC guard date changes.

Order cost is selected in SQL only for finance.read OR buyer, exactly matching existing purchase-orders policy; other readers never load unit_cost. Operational projections omit approved_by and actor IDs. Tenant-only batched label lookups preserve missing parent labels as null. Receipt accepted is gross received (including defects), outstanding=max(0,quantity-accepted), matching legacy semantics. Monetary total uses Decimal cents.

Lot usable means remaining>0, expires_on>UTC guard date, not quarantined, matching existing issue/FEFO rules. It describes registered receipt remainder, not verified physical inventory. Filters can overlap (expired and quarantined). No stock changes, write gates or quarantine rules are changed. Explicit issue detail exports only validated allocation fields and redacts references whose receipt/order/SKU ownership cannot be established. Unknown parent sources remain visible as unavailable, without cross-tenant labels.

No models, migrations, main registration, frontend migration, real database writes or integrations belong to this isolated foundation. Legacy unbounded routes remain; frontend conversion and production query/index evidence are subsequent work. Tests use temporary synthetic SQLite only; focused verification is recorded separately, never presented as a full release suite.
