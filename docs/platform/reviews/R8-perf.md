## Reviewer 8: performance and technical health (stand :13110, code b2bbc25)

I measured about 140 GET endpoints, 6 calls each (1 cold, 5 warm). Other reviewers were using the stand at the same time, so timings carry some noise. Nothing was changed, and I removed /tmp/claude-review-8 when done.

### 1. Latency, top 15 by worst time (ms)
| Endpoint | cold | warm p50 | p95 | size |
|---|---|---|---|---|
| /v3/sales/focus | **12270** | 885 | 1110 | 6 KB |
| /v3/finance/advanced/fees?month= | **4514** | 172 | 241 | 60 KB |
| /v3/finance/payouts | 3947 | **4169** | 4261 | 5 KB |
| /v3/finance/advanced/payouts | 3732 | 3767 | 4170 | 5 KB |
| /v3/finance/advanced/wb/operations | 2946 | 3036 | 6006 | 39 KB |
| /v3/finance/advanced/wb | 2540 | 2713 | 3178 | 110 KB |
| /v3/sales/signals | 1914 | 2226 | 2932 | **3.2 MB** |
| /v3/sales/prices | 1768 | 1863 | 2443 | 233 KB |
| /v3/sales/geo?days=365 | 1117 | 548 | 570 | 52 KB |
| /v3/products/{sku} | 883 | 514 | 682 | 105 KB |
| /v3/sales/funnel | 138 | 326 | 891 | 135 KB |
| /v3/costs (repeat run) | 774 | 314 | 361 | 24 KB |
| /v3/feedback/insights | 643 | 20 | 27 | 22 KB |
| /v3/finance/unit?month= | 165 | 164 | 616 | **1.08 MB** |
| /v3/actions | 76 | 61 | 579 | **1.53 MB** |

Everything else answers in under 250 ms; tasks, tables, team and settings are mostly 10–90 ms. Database tables are small (fact_sku_day 11k rows, audit 37k), so most of the time goes to Python CPU and to parsing JSON.

### 2. Findings
| # | Sev | Where | Issue | Evidence | Fix |
|---|---|---|---|---|---|
| 1 | HIGH | `payouts_v2.wb_payout()/overview` (used by /finance/payouts and /finance/advanced/payouts) | `marketplace_facts.raw` is `json`, not `jsonb`. Each `raw->>key` re-parses the whole document, about 10 times per row, over 63.8k WB finance rows. | Profiled: 1 query = 7.2 s. EXPLAIN ANALYZE 9.8 s; the same query with `json_to_record(raw)` (one parse) = 1.4 s. | Short term: `json_to_record`. Proper fix: store payout components as numeric columns at ingest (or a daily finance fact table), then snapshot the result. Consider migrating `raw` to jsonb. |
| 2 | HIGH | `platform_ops_cache.cached` | The cache is cleared by its own side effects. Its mark is the newest audit row of any action, which includes `platform.snapshot_*` (written by the worker every tick and by stale GET /pnl and /myday), `auth.*` and prefs. TTL is 30 s and the key is per user. | 4 back-to-back /finance/payouts calls: 3.8–4.3 s each; /costs 774/314/361. | Exclude snapshot, auth and prefs rows. Pass domain `audit_prefixes` everywhere, as /fees already does. Better: share a data watermark with the snapshots. |
| 3 | HIGH | Deployment: a single uvicorn process, sync handlers | Heavy handlers hold the GIL and slow every other request. The DB pool is the default 5+10. | /v3/me p50 13 ms → **484 ms** (max 930) while 3 clients load signals; signals itself 1.8 → 4.3 s. | Move heavy reads to the snapshot worker; then `--workers 3` (the in-process caches must move to the DB first). Size the pool to match. |
| 4 | HIGH | `platform_snapshots.tick` / watermark | Snapshots are recomputed almost constantly. The watermark includes MarketplaceJob and FactSKUDay `updated_at`, which change on every marketplace load. Snapshots are keyed per user × 4 kinds × 3 months. | Prod snapshots service: 4h19m CPU in 11h15m (about 38% of a core), ~120 ticks/h, 5–8 refreshes per tick. | Watermark per kind; minimum refresh interval; share non-personal kinds by ACL hash instead of user id. |
| 5 | HIGH | `apps/worker/cycle.py:38` (prod `~/Foodautoteam` 5c52b19) | The prod shared worker also runs `platform_snapshots_tick` on the same prod DB as the dedicated snapshots service. | Same database host/name for both processes (credentials stripped before comparing). | Remove the stage from the cycle, or put it behind a flag. |
| 6 | MED-HIGH | `watermark()` and snapshot audit rows | Each refresh writes 3 audit rows: 11,953 today on the stand vs about 640 business rows per day. My estimate for prod is ~40k/day; I did not query the prod DB. `watermark()` runs count+max over audit with NOT LIKE (seq scan, 35 ms now, grows linearly). | pg_stat: audit 57k seq scans / 1.76 B tuples read; fact_sku_day 77k / 890 M; marketplace_sync_jobs 185k / 1.1 B. | Stop auditing request/claim (keep failures only). Indexes: `CREATE INDEX CONCURRENTLY ix_audit_biz ON audit(tenant_id, created_at DESC) WHERE action NOT LIKE 'platform.snapshot%' AND action NOT LIKE 'auth.%';` `… ix_mpjobs_tenant_upd ON marketplace_sync_jobs(tenant_id, updated_at DESC);` `… ix_fsd_tenant_upd ON fact_sku_day(tenant_id, updated_at DESC);`. Replace `count(*)` with a version counter. |
| 7 | HIGH | `/sales/focus` (`report_cache.stamp`) | Cold: 9 legacy reports run one after another (289 SQL, 12.9 s). Warm: 828 of 960 ms is 9× `count(marketplace_facts.id)`, because the stamp is recomputed for each report. The stamp includes jobs `updated_at`, so the page goes cold after every marketplace load. | cProfile on the stand. | Compute the stamp once per request, use max(updated_at) instead of count, and move focus into the snapshot worker. |
| 8 | MED | `wb_finance_v2.journal/overview` | No cache. Every page or search keystroke recomputes the whole `report_data` and then slices it. | 3.2 s per call (1.16 s of it a single `raw->>` query). | Cache by (filters, watermark); paginate in SQL. |
| 9 | MED | `/sales/signals` | Not cached. Returns 3.2 MB for 236 items (~8 KB each). Parses 20.6k raw JSON rows in Python. `money_v2.active_since` repeats queries (6× min(day) + jobs). | Profiled: 77 SQL, 1.8 s. | Serve the existing `sales_signals` worker output as a snapshot; move per-item `sources`/`suggestions` to the detail endpoint. |
| 10 | MED | `platform_sales_ui.prices` | `prices_v2.overview` runs twice per request (via `base.prices` and again on line 148). N+1: 77× `select(Fact)` per Ozon offer (line 162). `price_effect_v2.sales_days` parses 36.7k JSON rows (1.4 s). | 95 SQL, 2.2 s. | Reuse one overview result; bulk-load prices with an IN; take weekly sums from fact_sku_day. |
| 11 | MED | List payloads | /actions and /autopilot/decisions return full `payload`/`preview`/`request` blobs (one `card_update` row ≈110 KB). /finance/unit 1.08 MB; /sales/overview?period=365d 1.17 MB. Prod Caddy gzips; the stand API does not. | Response-shape analysis. | Return a lean projection in lists and full blobs on `/{id}`; cut `history` in /finance/unit. |
| 12 | MED | API memory | Stand API RSS went from 1.46 GB (6 min) to 1.89 GB (14 min), high-water 2.09 GB, under reviewer load. Caches deepcopy multi-MB dicts on store and on every hit. The host has 4.8 GB of 8 GB swap in use. | /proc status. | Cap caches by bytes and store serialized bytes. `MALLOC_ARENA_MAX=2`; set `MemoryMax` in the unit. |
| 13 | LOW-MED | `/products/{sku}` | 113 SQL per request; `reports_v3` aggregates repeated 7–8×, content sync pages loaded 5×. | 471 ms warm, 1.0 s cold. | Memoize within the request. |
| 14 | LOW | Frontend bundle | Initial JS (index + primitives + react) is 582 KB / 189 KB gz. Opening My day adds the LiveApp closure, +554 KB / 180 KB gz. Feedback `Insights.tsx:7` imports `ui/Chart` (echarts, 531 KB) statically, while other sections load it lazily, so Feedback totals 1.09 MB / 357 KB gz. Konva is lazy (fine). | Dependency closure of dist-current. | Load Chart lazily in Insights; trim the LiveApp static imports (ContextMenu, overlays, PeriodPicker). |
| 15 | LOW | Shared worker cycle | 4,478 cycles/day, average 4.3 s. Two stages cost the same every cycle: `telegram_menu` 2.05 s (long-poll) and `scheduler` 1.45 s. | worker_cycles data copied from prod, 13.11. | Run Telegram polling in its own loop. |

New tables (published_media, workspace_task_templates, ai_table_views, mp_actions, platform_read_snapshots) already have suitable indexes. The data is single-tenant, so plain `tenant_id` indexes are never selective; the unfiltered count/max queries in findings 5–7 need the composite or partial indexes above.

Most impact for the effort: findings 1, 2 and 5 (each is a one-line or SQL change), then 4, 6 and 7 for the steady load from snapshots and audit writes.
