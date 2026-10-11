# v59: opt-in local monthly and role dashboard capture — proposal

Status: independent preparation only. New model/service/router, a literal DDL template outside actual Alembic versions and synthetic tests exist. They are not registered in shared Base/env/main or the running worker. Original prompts 20.1/20.3 and 21.4 are requirements material, not evidence of company acceptance.

## Existing foundation and precise gap

`services/monthly_adoption_runtime.py` already captures manual role survey revisions and immutable manager reports from bounded survey/effort sources. `services/dashboard_history.py` already captures personal snapshots, bound to the authenticated actor and current permission scope. Neither has scheduled collection in `apps/worker/cycle.py`. Existing manual functionality stays available.

The missing mechanism is explicit, disabled-by-default scheduled capture. It must not fill surveys for people, reconstruct unobserved historic task queues, or impersonate an employee using Employee.roles. Employee records are not the authority for currently authenticated session roles.

## Two declared scopes

1. `monthly_adoption`: manager report for the latest closed business month, using existing survey/effort formulas and source caps. Expected roles and their manual source must be declared. No static manually entered operation counts are carried forward into later months. Initial automatic reports retain unknown normative-operation estimates where no suitable observed source exists. Self-reported hours, measured minutes, normative estimates and causal savings remain separate.
2. `role_dashboard`: current registered aggregate cards for an explicitly declared role profile. This is role-level history, not a personal dashboard snapshot or an employee performance record. Store at most the existing six whitelisted cards, never task titles, actions, employee identities or raw finance lines. Reuse existing card formulas and disclose their actual period basis; capture time is not external-source freshness.

Personal DashboardSnapshot records and manual MonthlyAdoptionReport evidence are not rewritten. A new scheduled evidence record has its own policy/profile scope and lineage.

## Proposed policy contract

New mutable policy plus immutable capture evidence, isolated until approved integration. A policy contains kind, declared scope, CAS version, enabled=false, source_note, saved company-calendar version/hash, local run time, and technical last-attempt time. Kind-specific fields are explicit role profile or expected_roles plus role_scope_source. Finite role codes come from existing application roles. No default company role list, external account or automatic enablement.

Configuration requires head/admin, automation.write and the relevant aggregate permission. Monthly configuration/read requires the existing manager finance.read gate. Role-profile configuration must hold every permission granted to that profile; financial cards require finance.read. Any application permission-profile or chosen calendar change blocks capture until an explicit CAS reconfirmation. Policy declaration is not company acceptance.

Read permissions are checked against current caller roles and permissions before loading evidence JSON. Head/admin may read authorized profiles; another role may read only its declared role profile. Finance fields are omitted or blocked under current rights, including historical detail. No hash derived from private finance sources is exposed to callers lacking finance.read.

Proposed endpoints: policy page/exact and CAS PUT; bounded evidence history page25/max100 and exact; explicit preview/current-source verification. UUID idempotency keys bind the complete original configuration body. Unknown write outcome keeps the original body/key for retry; no silent changed-body retry.

## Scheduling and transactional boundaries

Daily profile capture records actual execution as_of and the associated local business date. Monthly capture records the latest closed month and the actual observation time. It cannot assert month-end task status when current Task.status is the available source. No catch-up backfill or fabricated missing days/months. Disabling a policy prevents collection.

One successful automatic capture per policy/business period; a policy edit does not create a second automatic period record. Explicit manual correction remains a separate evidence action with lineage. Per-policy transaction locks and rechecks enabled/version/calendar/permission-profile before source reads. Source capture, immutable evidence, audit and any generic internal notification commit atomically. No external notifications, email, publication or personal text.

Existing monthly `record(engine, ...)` owns a separate transaction and dashboard `save(...)` commits internally. Calling either naively inside the worker would break atomicity. Integration must use a bounded source adapter and insert the scheduled snapshot in the worker-owned transaction. PostgreSQL uses a consistent source snapshot with a documented lock order; SQLite acquires the initial writer lease before source validation. One failing policy does not suppress other policies or worker stages.

## Bounded and honest sources

Reuse monthly caps: at most1000 combined evidence items and2MiB captured canonical input. Role cards remain bounded by existing source limits. SQL preflight caps apply to the actual materializing queries. Truncation produces unknown/insufficient evidence, never partial reliable totals. Missing surveys are missing, not zero. Saved evidence has canonical source/profile/period hashes, policy version and captured calendar basis; replay uses only frozen inputs.

An optional later extension can estimate current norms against observed TaskTransitionFact `mode=rule` done events with frozen role/type. Those are observed closing events, potentially repeated after reopen; they are not first-ever completions or proven saved working hours. Current TaskTimeNorm is not a historical norm valid at the event date. This extension is outside the initial scope.

## Required checks before runtime integration

- Disabled policy causes no source reads/captures; current role/profile/calendar revocation prevents collection, including concurrent writes.
- Same period cannot duplicate under concurrent workers or UUID replay; any audit/evidence failure rolls back the whole capture, while another policy still succeeds.
- Missing survey/month/day, capped source, changed calendar, late run and finance-right removal remain explicit unknown/stale/redacted states; frozen replay never asks current sources to rebuild historical evidence.

This mechanism needs company role scope, calendar and optional schedule confirmation before enabling. Its local infrastructure, limits, authorization and synthetic tests can be developed without external integrations or real personal data.

## Exact prepared contract

New files are `automatic_capture_models.py`, `services/automatic_capture.py`, `domains/automatic_capture.py`, `scripts/migration_templates/automatic_capture.py`, `tests/test_automatic_capture.py`. Three independent tables: mutable automatic_capture_policies and append-only automatic_capture_configurations/automatic_capture_evidence. Configuration and evidence hashes bind the current policy and frozen observations; policy kind/profile identity cannot be edited or deleted.

Unmounted routes:

- `GET /automatic-capture/options`: available current permission profiles/hash, saved calendar/hash or null, disabled default.
- `GET /automatic-capture/policies-page`: scalar metadata25/max100, cursor bound to current actor/tenant/permissions; no configuration JSON/private source hash.
- `POST /automatic-capture/policies`, `PUT /automatic-capture/policies/{id}`: body `{version,kind,profile_role,enabled=false,accepted_permissions,accepted_profile_hash,calendar_version,calendar_hash,run_minute,expected_roles=[],role_scope_source=null,source_note,idempotency_key:UUID}`. Monthly kind requires head profile and declared nonempty expected_roles/source; dashboard excludes those monthly fields. Return current configuration/version/unchanged, or original recorded configuration on exact replay.
- `GET /automatic-capture/policies/{id}`: current configuration with current ACL and immutable-head binding.
- `GET /automatic-capture/policies/{id}/history-page`: capture metadata25/max100, cursor, no snapshot/private source hash.
- `GET /automatic-capture/history/{id}`: bounded immutable frozen snapshot/source hash after current scope and finance authorization. `source_current:null` means no claim of present freshness. Monthly frozen replay uses captured inputs only; dashboard replay is a frozen observation, not reconstructed current cards.
- `GET /automatic-capture/policies/{id}/configuration-history-page`: scalar configuration metadata25/max100, current role-profile ACL, no snapshot/source hash.
- `GET /automatic-capture/policies/{id}/configuration-history/{evidence_id}`: selected and immediate predecessor fingerprints checked, bounded full declaration only for head/admin with automation.write and finance.read. This does not claim a full cryptographic chain.
- `POST /automatic-capture/policies/{id}/preview`: explicit read-only calculation under current caller/profile/calendar authorization, permitted for a disabled policy. No scheduling clocks, audit capture fact, dedup key or immutable worker evidence is changed. Returns `{policy_id,policy_version,kind,profile_role,source,as_of,manual_preview:true,immutable_capture:false,enabled,external_writes:0,source_current:true}`.

Standalone `capture_one(engine,id,instant)` and `tick(engine,instant,batch25/max100)` are intentionally not worker hooks. Monthly attempts are due only on local day1 after declared minute; missing that day yields `missed_monthly_run_no_backfill`. Dashboard attempts capture only actual current local day. Technical attempts do not alter configuration CAS/hash. Capture uniqueness is policy/business_period irrespective of later configuration version.

Monthly free survey notes and correction text are removed from scheduled source inputs; actor references are pseudonymized after original survey-chain verification, and sanitized correction links are rebuilt. Declared source references and calendar metadata remain manual inputs, not proof of company truth. The scheduler neither creates survey responses nor carries forward static normative operation counts.

The DDL template adds only its three tables, immutable SQL guards with insertion byte caps and permanent policy scope guards; downgrade refuses any populated owned table before dropping anything. Actual revision parent, shared registration, current-schema drift, restore fixtures and mounted UI still require a separate integration stage.

Prepared proof including the approved read-only API extension:37 focused tests passed with the owned local PostgreSQL available (34 SQLite/HTTP tests and3 native tests, including two concurrent-worker scopes and native SQL/audit rollback),19.02s. Targeted Ruff passed. Native fixtures use independently named temporary schemas and remove them; no live business records were touched. This is not a full application suite, actual migration, production worker or company acceptance claim.

Frontend preparation: `AutomaticCaptureWorkspace.tsx`/CSS accepts `{user,notify?}` but is not mounted. Type/profile/time are explicit choices; the initial new policy is disabled, current calendar/profile rights require manual confirmation. Unknown write outcomes preserve the exact body/UUID, and confirmed writes remain locked until current/list/configuration-history/capture-history/options all reread successfully. Manual preview and immutable scheduled observations have separate labels. No full source JSON or personal task actions are rendered.20 focused frontend tests, TypeScript and scoped ESLint passed before the repository dependency refresh; no build or runtime acceptance is claimed here.
