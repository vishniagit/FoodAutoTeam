# Scoped demand foundation · v41 preparation

Pure `services/scoped_forecast.py` is not mounted and does not replace planning or saved forecast decisions. Historical `weighted56-v1`/`seasonal-calendar56-v1` rows remain untouched. This document describes a prepared contract, not a completed runtime feature or company acceptance.

`Scope(channel: WB|Ozon|null, manual_account_label: string|null)` filters exact recorded labels. An account label requires a channel; labels are not IntegrationAccount identities, credentials or evidence of authenticated external coverage. All-null is an explicitly declared union of recorded channel/account labels. `RawObservation` contains only date, channel, label, integer units and registered stock. No financial amounts enter this source/hash.

`capture(rows, scope, as_of, timezone, starts_on)` accepts typed immutable observations, dates2000–2100, a valid IANA timezone and a range no longer than1100days. Current/future days are excluded. Input iteration stops after50001 rows; raw UTF8 is bounded below2MiB with64KiB reserved for frozen metadata/report. Duplicates, unsupported facts, excessive daily aggregates and caps fail closed: no partially reliable result. Complete frozen JSON is checked against2MiB. Date is explicitly supplied by the caller; runtime must calculate it from the tenant BusinessCalendar before reading sources.

Algorithms are `weighted56-scoped-v2` and `seasonal-calendar56-scoped-v2`. Existing arithmetic kernels are reused. The baseline kernel still uses the last56 recorded dates, not a claim of calendar-weighted56dates. Each scoped date is censored when the label set differs from the recorded union or a contributing row has registered stock0. Missing dates are not inserted as zeros. Coverage separates actual OOS, incomplete labels and overlap, with external verification alwaysfalse. An observed zero demand is distinct from unknown/insufficient history.

`forecast(source, mode, season, manual_daily, correction_reason, manual_profile, inventory)` yields demand/coverage/backtest only. Insufficient sources have null daily and empty projections; manual daily does not repair their reliability. Flat manual quantities retain exact6-decimal unit precision, including fractional weekly demand. Seasonal manual profiles are declared assumptions. Rolling targets independently recompute prior-only label unions and predictions; current manual profiles/scalars/daily corrections are excluded from validation. MAE/MAPE do not establish an accuracy guarantee; zero actual demand has undefined MAPE.

Optional `GlobalInventory` is explicitly tenant-SKU registered/available/transit data, not an allocation to the selected platform/account or physical verification. It is presented separately and does not enter this module's demand arithmetic. `recommendation_integrated:false` and `external_writes:false` are intentional: procurement math, source locks, API and UI still need implementation.

`freeze` captures source, exact scenario and inventory metadata; `replay` reconstructs this JSON with no database reads and reports equality. Source hashes omit capture timestamps. This deterministic hash is not a signature or external attestation; runtime persistence must retain append-only evidence and tenant ACL.

Required runtime integration after independent clearance:

1. Add an explicit opt-in demand scope to Scenario; omit it from historical/default compatibility shape. Decide separately whether all future baseline requests move to bounded v2 or only explicit opt-in does.
2. Read bounded scalar SalesDay sources using tenant/SKU and exact declared scope, strictly before the tenant-local business date. Freeze source guards and full raw inputs; caps must block procurement even if manual daily was supplied.
3. Keep tenant-SKU global stock/transit/shelf policy separate and visibly labelled; do not synthesize marketplace allocations. Apply existing baseline or seasonal horizon/MOQ/pack/shelf rules to the selected demand, and prevent treating several scoped results as additive company orders.
4. Dispatch saved ForecastDecision replay by algorithm version. Preserve every v1 branch/row. SQLite source write fence and PostgreSQL source locks must precede calculation and capture; SKU CAS, supplier/current-source checks, roles and private cost redaction remain required.
5. Add opt-in UI controls, scoped source explanation, exact selected references and stale-request guards. Prove new API/replay/tenant/cap/calendar tests plus legacy v1 replay, actual PostgreSQL and readonly browser before considering the runtime stage checked.

Prepared checks:30 scoped pure tests +27 existing seasonal kernel tests passed together **57/4.33s**, Ruff clean. They are not part of full-v38. v39/v40/v41 preparation is excluded from accepted v38 collection.
