## Reviewer 9: data integrity, migrations and backend code quality (INT at b2bbc25)

**Overall:** the migrations are sound. No blockers. The main problems are 8 hand-written xlsx builders that disagree with each other (money format, formula guard, audit, size caps) and the Audit table being used as business state.

**Checks I ran, all clean:**
- `alembic heads` returns a single head, `f3c4d5e6a7b8`.
- Fresh SQLite `upgrade head` followed by `compare_metadata` (with and without type comparison) shows **0 differences** between models and migrations.
- Downgrading to `d6b2a8f4c0e1` and upgrading back to head on SQLite works.
- The stand DB (read-only) is at `f3c4d5e6a7b8`. `ai_table_views` has 6 grid views and 1 chart view, the `layout` backfill is present, and `onec_stock_settings.notification_role` is `buyer`.
- 14 wave-3 test files: **340 passed**.
- PostgreSQL lock safety: `p26` and `p27` add NOT NULL columns with constant server defaults (fast default, no table rewrite). `d19c6a4e2b01` re-creates a CHECK constraint on a small table. Merge chain f1 → f2 → p27, with p26 branching off f1 and f3 merging them, is sane.

### Findings

| # | Sev | file:line | Issue | Evidence | Fix |
|---|---|---|---|---|---|
| 1 | **High** | `services/platform_finance_advanced.py:13`, `services/platform_procurement.py:159` | Money format `# ##0,00" ₽"` / `# ##0,00 ₽`. In xlsx format codes `,` means thousands grouping and `.` means decimal point, so there is no decimal part and kopecks are rounded away in Excel. | `tests/test_platform_procurement.py:182` asserts this exact wrong string, so the bug is locked in. I could not render it: no LibreOffice locally. | Use one constant, `#,##0.00\ "₽"`, and fix the test. |
| 2 | Med | `platform_exports.py:16`, `platform_finance_input.py:223`, `platform_charts.py:76`, `platform_catalog.py:210` | The other money formats use a literal space (`# ##0.00`). Excel treats that space as fixed text, so 1234567.89 shows as "1234 567.89". There are 5 different money formats across the exports. | grep for `##0` | Same shared constant as #1. |
| 3 | Med | `domains/platform_v3/finance_input.py:195-240`, `finance_advanced.py:209`, `procurement_ops.py:177`, `task_tools.py:110`, `platform_charts.export` | Financial, P&L, payroll-scoped and task exports write **no audit event**. Sales, report and order exports do (`platform_exports.py:118`, `platform_procurement.py:181`). | Read the code | Log a `*.exported` event (filters, row count) everywhere through one shared `finish()`. |
| 4 | Med | `services/published_media.py:120-123,149-155`; `task_tools.py:40`; `platform_catalog.py:142` | Audit is used as business state: the asset→publication link is stored only as `media.linked` audit rows and looked up via `detail->>'asset_id'`. The stand's `audit` table (37k rows, no retention job) has no index on `action` or on the JSON paths. | `pg_indexes` on the stand: only `(tenant_id)` and `(tenant_id, created_at, id)` | Add a `published_media_links(asset_id, publication_id)` table, or at least an `(tenant_id, action)` index. |
| 5 | Med | `domains/platform_v3/task_tools.py:117` | Formula guard prefixes `'`, which openpyxl writes as literal text: "-10% скидка" exports as "'-10% скидка". Every other builder uses `data_type='s'`. | Read the code | Use the shared `data_type='s'` helper. |
| 6 | Med | `task_tools.py:118-127`; `platform_exports.py:207-212` | Export pagination loops have no cap and build everything in memory, then base64-encode it. Finance caps at 20,000 rows and catalog at 5,000. | Read the code | Shared row cap that returns 422. |
| 7 | Med | `platform_exports.py:66,135`; `task_tools.py:123`; `procurement_ops.py:85` | Inconsistent time zones. Timestamps are made naive by dropping tz info without converting (shown as UTC but unlabelled), task due dates are written in UTC, and `date.today()` uses the server's local date while the rest uses Moscow time (`ZONE`). | Read the code | Convert to Europe/Moscow before stripping tz, or label columns "UTC". |
| 8 | Low | `migrations/versions/e7c3b9a5d1f2_task_tools.py:27`, `p26a1b2c3d4e…:17` | Downgrades silently drop tenant templates and saved layouts. `e7c3a9b5d1f0` guards non-empty data; these two don't. | Read the code | Same row-count guard, or document the data loss. |
| 9 | Low | `migrations/versions/f1a2b3c4d5e6…`, `p26a1b2c3d4e`, `p27a1b2c3d4e` | Revision IDs are hand-typed patterns, not random, so future hand-picked IDs could collide. | — | Use `alembic revision` IDs. |
| 10 | Low | `services/recurring_v2.py:25-32` with `tick` | `on_or_after` raises an `HTTPException` inside the worker. One tenant's calendar with no working day in a year aborts the tick for all remaining schedules. | Read the code | Catch per schedule, log it, then continue. |
| 11 | Low | `domains/pnl.py:48` used by `finance_input.py:72,182` | `persist` turns every `IntegrityError` into "Другой запрос изменил месяц", including a cost-import `request_key` race or a plan id clash. | Read the code | Use a message specific to each operation. |
| 12 | Low | `services/platform_finance_input.py:153-154` | `str(exc)` is returned for `KeyError`/`OSError`/`BadZipFile`, which leaks English zip/openpyxl internals to the user. | Read the code | Return one fixed Russian message. |
| 13 | Low | `services/platform_catalog.py:216` | `float(cell.value)` on price/cost: float money, and a 500 error on any non-numeric cell. | Read the code | `Decimal(str(v))` inside try, else keep it as text. |
| 14 | Low | `services/published_media.py:97-100` | A test-only SQLite `BEGIN` workaround lives in production code. | Read the code | Move it to the session or engine setup. |
| 15 | Low | `services/platform_charts.py:50-90` | The chart export writes rows sent by the client but labels them as platform data ("Основание…"), with the author stamped. | Read the code | Re-query on the server, or label it as a "client snapshot". |

### Refactors worth doing now
1. **One `xlsx_export` module.** Shared `sheet()`, `finish()` (audit, conditions sheet, timestamp, row and size cap), a `MONEY`/`DATE` constant, a string formula guard and one response contract. Today three styles exist: a binary `Response`, base64 JSON, and `ShipmentWorkbook` with its own mime field. This replaces the 8 builders in `platform_exports`, `platform_finance_input`, `platform_finance_advanced`, `platform_procurement`, `procurement_ops`, `task_tools`, `platform_charts` and `platform_catalog`, and fixes findings 1–3 and 5–7.
2. **A golden-file test for exports.** Assert the number format, `data_type` and audit row for each export endpoint, and remove the assertion on `'# ##0,00 ₽'`.
3. **Stop reading the Audit table for business state.** Give media links a proper table, and add an `audit(tenant_id, action, created_at)` index for history and cache-invalidation queries (`platform_ops_cache.cached` now filters on `action LIKE`).
4. **One downgrade policy for migrations that hold user data.** Guard or document it, ideally with a small helper.
5. **Per-schedule error isolation** in the worker ticks (`recurring_v2.tick`, `onec_stock.freshness_tick`).

No changes were made. My scratch files on the server are in `/tmp/claude-review-9/` (a temporary SQLite DB and scripts only).
