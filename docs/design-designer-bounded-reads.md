# Designer bounded reads (isolated, unmounted foundation)

New read-only APIs require design.read and preserve existing design.write, project/preset-version validation, PNG processing, approvals and every original authenticated image endpoint. No models, migrations, runtime mounting, UI conversion, source data changes or external publication belong to this foundation.

- GET `/design/projects-page`: limit25/max100, cursor, q<=120 literal Unicode title/SKUcode/name, sku_id, exact category, status draft/review/approved/rejected.
- GET `/design/assets-page`: same bounded paging/search/SKU/category, kind source/render.
- GET `/design/presets-page`: bounded paging and literal name search. Presets have no SKU/category/status in the current model, so those filters are not fabricated.
- GET `/design-read/projects/{id}`, `/assets/{id}`, `/presets/{id}`: explicit tenant-scoped detail, no-store.

Page envelope is existing items/next_cursor/has_more/limit/as_of/consistency/cursor_signed. Ordering uses created_at DESC/id DESC, stable tie bookmarks; this is not modified-date ordering or a repeatable-read snapshot. Unsigned cursor scope fingerprints prevent accidental tenant/actor/permission/filter reuse but never replace tenant predicates. Changes and backdated inserts remain possible.

Lists load only scalar metadata. They exclude image bytes, rights/creator/approved_by/brief/settings JSON, current color token bodies and all SKU financial fields. Page-only batched tenant-qualified references supply labels/source hashes/current SKU/preset versions. Wrong-SKU/foreign asset references and foreign parent labels are unavailable, not resolved through cross-tenant lookups. Same-origin image_url reuses `/api/design/assets/{id}/image`; downloading still rechecks actual legacy design.read/tenant authorization. No raw filesystem paths or external image URLs are emitted.

Exact asset detail adds the operator's rights statement with manual_unverified_usage_statement, hash and dimensions, without claiming a license check. Exact preset detail supplies current scalar colors/font/version. Exact project detail checks settings JSON size in SQL before materialization and rejects >2MiB or unsupported structure; it returns actual saved composition/preset snapshot and current reference metadata. Current preset version mismatch is disclosed separately, not silently replaced. Project settings support the actual existing headline/caption/layout and preset fields; unsupported layers/body tokens are not invented.

There is no immutable project-revision table or saved historical composition chain in the current model. Project PNG renders are separate SKU assets without project_id linkage; they cannot honestly be labelled a complete per-project history. Detail therefore declares history.available=false, immutable_project_revision_snapshots_not_stored, render_assets_saved_separately=true. Any later history implementation must add actual provenance instead of deriving it from unrelated SKU assets or exposing private audit payloads.

New temporary SQLite focused tests prove page25 bounds, ties/terminal page, tenant/role/permission/filter cursor gates, Unicode literal search, SQL private-body exclusion, exact detail limits, missing/wrong-SKU references and unchanged original image ACL. Native PostgreSQL performance/index validation and frontend conversion are later stages; no production acceptance is claimed by this preparation.
