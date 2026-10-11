# Monthly adoption migration preparation

This is a design template outside `migrations/versions`. It is not registered or applied. The current full v41 run must finish before creating the next actual revision and registering these models.

The prepared model module is `apps/api/monthly_adoption_models.py`. Two new tables are additive; existing tables, rows, and schema versions remain untouched in this preparation.

- `monthly_survey_evidence`: opaque ID, tenant, authenticated actor, role, business month, revision, previous/evidence/request hashes, idempotency key, immutable primitive evidence JSON, aware created timestamp. Unique `(tenant_id,actor,role,business_month,revision)` and `(tenant_id,actor,idempotency_key)`. Indexes cover own-role/month cursor history and tenant/month source capture.
- `monthly_adoption_reports`: opaque ID, tenant, actor, month, timezone, idempotency/request/source hashes, frozen snapshot JSON, bounded source-version JSON, aware created timestamp. Unique `(tenant_id,idempotency_key)`; tenant history and month history composite indexes.

The actual migration must copy the explicit frozen column/index schema rather than import current model metadata. Its revision and parent are determined only when integration is authorized. These tables require SQL append-only protection as well as the already prepared ORM guards.

SQLite guard template, separately for both tables and both verbs:

```sql
CREATE TRIGGER monthly_survey_evidence_no_update
BEFORE UPDATE ON monthly_survey_evidence
BEGIN SELECT RAISE(ABORT, 'monthly survey evidence is append-only'); END;
```

Use an equivalent `BEFORE DELETE` trigger and both triggers for `monthly_adoption_reports`. PostgreSQL should install a narrowly named reject function and per-table `BEFORE UPDATE OR DELETE FOR EACH ROW` triggers. Do not modify audit triggers or other business evidence guards.

Downgrade must first test both tables for any stored row and refuse before any DDL if either contains evidence. On an empty database, remove the new triggers/functions, indexes, and tables in reverse order. No destructive reset or orphaned evidence is acceptable.

Integration checks: SQLite and PostgreSQL upgrade/downgrade/upgrade on temporary databases; full current metadata comparison; exact unique/index shape with PostgreSQL constraint-backed indexes handled explicitly; direct SQL UPDATE/DELETE failures on both tables; filled downgrade refusal for each table before any schema change; rollback on audit failure; fresh database roundtrip and restore synthetic evidence proofs. Historical metadata tests may exclude only these future tables and their indexes when comparing older frozen revisions. The full current Alembic drift check must keep them included.
