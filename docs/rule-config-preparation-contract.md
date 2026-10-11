# Versioned internal rule configuration — future v49 preparation

This slice is isolated preparation. Its router is not mounted, its model uses
`RuleConfigBase`, and its migration is outside Alembic's versions directory.
It does not change the working Rule model, scheduler, manual run, or enabled
defaults. Production integration and acceptance remain pending.

## Existing behavior and integration boundary

The existing `rules` row contains configuration and runtime bookkeeping, but
has no configuration CAS version. Existing PUT can overwrite another editor.
The only supported current internal rule is `stock_low`; it creates or resolves
local work and performs no external marketplace action.

At integration, add `config_version` with server default 1, preserving every
existing enabled/threshold/schedule value. The first explicit save observes the
current version-1 configuration and records an `observed_current` baseline.
Its original author and original configuration time remain unknown. The actual
save records version 2. No earlier history is reconstructed.

All configuration writes lock the tenant-qualified Rule row and use SQL CAS.
SQLite obtains a write lease before reading. Runtime `next_run_at`,
`last_run_at`, `last_result`, and `updated_at` are excluded from the configuration
hash and configuration version. Scheduler integration must lock and refresh the
same Rule row **before** deriving its scheduling interval and claiming a run;
the existing cached pre-claim read is insufficient for this contract. Manual
run already locks Rule and must continue doing so. Neither runtime path should
increment configuration version or append a configured-history record.

## Transport contract

All routes require the existing `automation.write` permission and return
`Cache-Control: no-store`. No additional company role acceptance is implied.

Prefix: `/automation-config/rules/{rule_id}`.

GET returns:

```json
{
  "configuration": {
    "id": "rule-id", "kind": "stock_low", "enabled": true,
    "threshold": 100, "schedule_minutes": 15, "config_version": 1
  },
  "config_hash": "sha256",
  "runtime": {"next_run_at": null, "last_run_at": null},
  "history_state": "not_recorded",
  "latest_evidence_id": null,
  "configuration_version_basis": "explicit_config_only_runtime_bookkeeping_excluded",
  "external_writes": 0
}
```

`history_state` is `not_recorded` only for an untouched version 1, `available`
for a valid latest receipt matching the current configuration, or
`invalid_or_untracked`. Invalid/missing later history blocks writes; repairing
it is outside this preparation.

PUT uses a complete explicit configuration:

```json
{
  "version": 1, "enabled": true, "threshold": 100,
  "schedule_minutes": 15, "source_note": "Manual internal policy",
  "idempotency_key": "00000000-0000-4000-8000-000000000001"
}
```

Version is a strict integer 1..1,000,000,000; threshold a strict integer
1..1,000,000; schedule a strict integer 0..10,080 minutes (0 disables scheduled
runs); enabled is a strict boolean. Source note is 3..2,000 characters and must
contain meaningful non-whitespace text. Key is a UUID. Extra fields are rejected.
An enabled positive schedule makes its next run due now; disabling or schedule
0 clears `next_run_at`. This is existing scheduling behavior, not automatic
business activation from a read request.

PUT returns the current GET envelope plus `evidence` and `unchanged`.
Server-derived request hash covers the complete normalized body. Identical key
and body returns the same receipt without a second update, even after a later
configuration save. A changed body under the same key, stale version, or
untracked current configuration returns 409. Historical replay does not roll
back the current configuration. An uncertain request may only replay its exact
frozen body and UUID; it must not silently acquire a newer version.

GET `/history-page?limit=25&cursor=...` returns `items`, `next_cursor`,
`has_more`, `limit`, `as_of`, and `cursor_signed: false`. Maximum limit is 100.
The keyset cursor binds tenant, subject, roles, permissions, and Rule ID. Bulk
history excludes snapshot JSON.

Receipt metadata contains `id`, `rule_id`, `config_version`, `action`,
`observed_at`, `configured_at`, `source_note`, `snapshot_hash`, `request_hash`,
`is_current_version`, `external_writes`, and `old_configuration_author_known`.
For `observed_current`, configured time and request hash are null and original
author is unknown. Actor identity is never returned.

GET `/evidence/{evidence_id}` returns receipt metadata plus `integrity`:
`verified` or `invalid`, and `snapshot` (null when invalid). A verified snapshot
contains only `{before, after, source_note, action, external_writes}`; before is
null for an observed baseline, otherwise both configurations use the GET
whitelist. Snapshot JSON is bounded at 16 KiB before decoding. No runtime result
payload, financial field, secret reference, raw actor, or external call is part
of this evidence.

## Storage and proof

`RuleConfigEvidence` has one immutable record per tenant/Rule/configuration
version, unique tenant/Rule/idempotency key, and an index on
tenant/Rule/observed time/ID. ORM and SQLite/PostgreSQL SQL guards reject UPDATE
and DELETE. Raw INSERT rejects oversized snapshots and bounded note/hash/key
violations. The outside-versions template refuses downgrade if any receipt
exists or any Rule version differs from 1; it preserves original Rule values
when unused.

Tests use isolated temporary SQLite or owned UUID PostgreSQL schemas. They
exercise exact replay, stale CAS, tenant/rights, initial legacy observation,
rollback of configuration plus both receipts, runtime/configuration separation,
immutable SQL guards, bounded pagination, used/empty downgrade, and concurrent
PostgreSQL editors. They do not establish that the current production scheduler
has been integrated or that deployment is accepted.
