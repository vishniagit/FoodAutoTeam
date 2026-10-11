# Monthly adoption evidence: prepared local foundation

Status: v42 integration preparation. The pure module has no database effects. Separate models, runtime, router, and additive migration `a947dc129e31` have now been prepared; release mounting and live migration remain controlled by the parent release workflow. No worker or automatic survey execution is implemented. These new tests were created after the v41 full-suite collection and do not belong to that release's result.

Requirement 21.4 supplies the goal of monthly role surveys and reports. It does not supply a company role census, completed-task timestamps, measured financial effects, or company acceptance. This foundation captures declared evidence without supplying those missing facts.

## Frozen input and correction contract

Algorithm `monthly-adoption-evidence-v1` accepts a closed calendar month, an explicit IANA business timezone, and an aware capture instant. Month closure and survey observation dates use that timezone. Survey observations cannot be in the future or precede the month's closure.

`SurveyEvidence` contains opaque evidence and actor references, the role held for this answer, month, revision, previous evidence hash, observation instant, nullable usage/usefulness answers, nullable exact Decimal subjective saved hours, a manual source reference, and an optional private note. A correction is a new immutable revision with a reason. The complete author/role/month chain must start at revision 1, advance without gaps, reference the exact preceding hash, and have chronological observations. Forks, duplicate identities, and incomplete chains fail instead of arbitrarily selecting an answer. Only the latest revision contributes to respondent totals.

No default company role list is assumed. An optional explicit expected-role scope requires its own manual source. Observed roles are also represented; a role with no supplied evidence has no inferred measured hours. Usage percentages use known survey answers as their denominator, with unknown answers counted separately. Employee response rates remain null because no employee census was provided.

## Three separate time bases

1. Subjective saved hours are sums of respondents' declared estimates. They are not company saved hours or payroll effects.
2. Measured task points contain exact actual minutes, worked dates, source version, completion flags, and a frozen baseline. Baseline comparison requires complete operations, a completed task, consistent baseline evidence, `completed_task_active_minutes`, and a baseline period ending before the earliest work date. The difference may be negative and does not establish causal platform savings.
3. Normative estimates multiply explicitly declared operation counts by exact normative minutes. The count provenance is manual or immutable operation evidence. Current norms and counts are estimates, separate from measured effort. Task `updated_at`, open queues, and current statuses cannot stand in for monthly completion counts.

Measured task identities cannot repeat across roles; normative role/type entries cannot repeat. Monetary effects, company saved hours, and business metrics stay null. Existing registered business metrics require separate, permission-aware adapters before they can be added to this report.

## Bounds, hash, and replay

All numeric inputs reject floats, booleans, NaN, infinities, excessive precision, and oversized exponents. Counts are strict bounded integers. References and notes have explicit length limits. The combined input is limited to 1,000 records and the complete JSON artifact to 2 MiB. Iteration stops at record 1,001. Exceeding bounds or a caller-declared incomplete source produces an insufficient-data report with unknown aggregates and no partial numeric totals.

The snapshot stores canonical primitive inputs, the capture instant, and the report. Its source hash excludes the capture instant but includes the frozen source facts and revision chain. Replay revalidates and recomputes only that snapshot, without consulting current database rows. Summary roles contain no actor references, task IDs, private notes, or source reference text. The stored input and source hash still require access controls; a hash of private notes must not become an unrestricted public summary field.

`source_complete` means the supplied bounded capture is complete; it does not certify company census coverage, external source completeness, or financial verification.

## Proposed later persistence and access

Prepared persistence uses two append-only tables: survey evidence revisions and immutable monthly report snapshots. Survey uniqueness covers tenant, actor, role, month, and revision, plus actor-scoped tenant idempotency keys and exact request hashes. Reports freeze the complete evidence, algorithm, timezone, source hashes, and capture metadata. Corrections append rather than update earlier evidence; expected previous revision/hash protects concurrent corrections. Survey records freeze the declared timezone and calendar version too.

Runtime should derive the actor and allowed role from the authenticated tenant session. A person may attest only their own current role; head/admin report access is distinct from answering for other people. Financial-role notes and frozen financial evidence require current `finance.read`, including after permissions change. Nonfinancial summaries must omit other people's answers, private notes, and hashes derived from those private sources. No automatic surveys, outbound messages, generated answers, or company-acceptance decision is implied.

The prepared adapter reads bounded scalar existing effort records and their comparability evidence rather than accepting client assertions of measured validity. Normative operation counts are explicitly manual and reference existing enabled norms; missing norms block a reliable report. Current task completion status is labelled as a current source, not a historical monthly completion timestamp. SQLite writes serialize before source reads; PostgreSQL uses a repeatable-read snapshot, calendar source protection, and survey-chain advisory locks. Creation verifies CAS and source hashes, records an audited transaction atomically, and returns immutable idempotent replays. The new migration protects both tables against direct SQL UPDATE/DELETE and refuses populated downgrade before any DDL.

## Prepared API contract

All routes use the `/monthly-adoption` prefix and `Cache-Control: no-store`.

- `POST /surveys`: `{business_month,role,expected_revision,previous_hash?,idempotency_key,reported_at?,used_platform?,usefulness?,subjective_saved_hours?,source_ref,note?,correction_reason?}`. Decimal hours must be a string. First answer requires revision 0 and no previous hash; corrections require the current revision/hash and reason. Returns `{id,revision,evidence_hash,created_at,timezone,calendar_version,answer,basis,unchanged}`. The answer omits the opaque actor reference. Requires current own role and `tasks.write`.
- `GET /surveys?business_month=...&role=...&limit=25&cursor=...`: only own-role revision metadata, never full answers. Limits 1..100. Returns the existing cursor envelope `{items,next_cursor,has_more,limit,as_of,consistency,cursor_signed:false}`.
- `GET /survey-current?business_month=...&role=...`: `{current:own_answer_or_null,business_month,role}` ordered by revision, so timestamp ties do not select a wrong correction source.
- `GET /surveys/{id}`: exact own-role answer; foreign tenant/author is 404 and a removed role is forbidden.
- `POST /report-preview`: `{business_month,expected_roles?:[],role_scope_source?,normative_counts?:[{role,type_code,operation_count,source_ref}]}`. No client-supplied measured amounts, baselines, or current norm rates. Returns `{business_month,timezone,source_hash,report,company_accepted:false,captured_at,source_status:{complete,blockers}}`.
- `POST /reports`: preview input plus `{expected_source_hash,idempotency_key}`. Returns `{id,business_month,timezone,captured_at,source_hash,report,replay,company_accepted:false,source_status,source_basis,unchanged}`. Sources changed since preview return 409. Same key/body replays the frozen evidence even when current sources change; conflicting key/body returns 409.
- `GET /reports?business_month=...&limit=25&cursor=...`: metadata only, same bounded cursor envelope. `GET /reports/{id}` returns the frozen report/replay without raw individual answers or source notes.

Report access requires a current head/admin role and `finance.read`; report recording additionally uses `automation.write`. Ordinary survey authors cannot view aggregated other-role reports. Current finance-role access is required even for an author's own historical finance answer. JSON input is capped at 2 MiB before source SQL; the full frozen snapshot and versions are also capped. Source caps, inconsistent role/type measurements, or unavailable configured norms yield unknown report values and explicit source blockers. History bookmarks are current-row fences, not repeatable read snapshots.
