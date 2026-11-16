"""Connect an owner spreadsheet as a service-owned linked finance source (owner decision 15.11.2026).

Offline operator command; there is no HTTP path to service-owned sources.

    # dry run (default): shows what would be created
    python -m scripts.finance_source_connect connect --tenant demo --url URL --name "ТОНЯ ПП" \
        --sheets "затраты факт" --hour 3 --minute 30 --legacy-import 228fdc25-...
    python -m scripts.finance_source_connect connect ... --apply
    # run the queued job now (normally the finance-sources worker does it)
    python -m scripts.finance_source_connect sync --tenant demo --source ID --apply
    # review the latest preview and accept clean rows as the initial baseline
    python -m scripts.finance_source_connect accept --tenant demo --source ID [--activate] --apply
"""
import argparse
import json
import os
import re
from collections import Counter
from hashlib import sha256
from uuid import uuid4
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.finance_source_models import FinancialLinkedSource as Source, FinancialSourceRun as Run
from apps.api.opex_models import CashPayrollGrant
from apps.api.services import finance_sources, finance_sources_review as review, finance_sources_jobs as jobs
from apps.api.services.finance_source_access import SERVICE_ID, SERVICE_GRANT_REF, source_owner, worker_scope
from apps.api.services.finance_sources_download import google_document
from apps.api.services.audit import log

SERVICE_USER = lambda tenant: {'id': SERVICE_ID, 'tenant_id': tenant, 'roles': ['finance'], 'demo': False}


def connect(db, args):
    tenant = args.tenant
    profile = getattr(args, 'profile', 'team_finance_v1')
    unit = profile == 'unit_economics_v1'
    provider = 'google_drive_xlsx' if unit else 'google_sheets'
    if unit:
        if not re.fullmatch(r'[A-Za-z0-9_-]{10,120}', args.drive_id or ''): raise ValueError('Нужен --drive-id')
        document = args.drive_id
        url = 'https://drive.google.com/uc?export=download&id='+document
    else: document, url = google_document(args.url)
    existing = db.scalar(select(Source).where(Source.tenant_id == tenant, Source.document_id == document, Source.provider == provider))
    if existing:
        print(json.dumps({'exists': existing.id, 'owner': existing.owner_subject, 'version': existing.version}, ensure_ascii=False))
        return existing
    from apps.api.services.unit_workbook import SHEETS
    configuration = {'selected_sheets': SHEETS if unit else args.sheets,
        'schedule': {'hour': args.hour, 'minute': args.minute if args.minute is not None else (40 if unit else 30), 'timezone': 'Europe/Moscow'},
        'profile': profile, 'account_mapping': {}, 'private': True, 'legacy_import_id': args.legacy_import, 'service_owned': True}
    plan = {'document': document, 'url': url, 'name': args.name, 'owner': SERVICE_ID, 'configuration': configuration,
            'grant': bool(db.scalar(select(CashPayrollGrant.id).where(CashPayrollGrant.tenant_id == tenant,
                CashPayrollGrant.subject_hash == sha256(SERVICE_ID.encode()).hexdigest())))}
    print(json.dumps({'plan': plan}, ensure_ascii=False, indent=1))
    if not args.apply:
        return None
    user = SERVICE_USER(tenant)
    if not plan['grant']:
        db.add(CashPayrollGrant(tenant_id=tenant, subject_hash=sha256(SERVICE_ID.encode()).hexdigest(), source_ref=SERVICE_GRANT_REF))
        log(db, user, 'finance.payroll_grant_provisioned', {'subject': SERVICE_ID, 'reason': SERVICE_GRANT_REF, 'by': 'Claude'})
    source = Source(tenant_id=tenant, provider=provider, document_id=document, url=url, name=args.name or ('ЮНИТ ОБЩИЙ' if unit else 'ТОНЯ ПП'), owner_subject=SERVICE_ID,
        owner_roles=['finance'], configuration=configuration, enabled=False)
    db.add(source); db.flush()
    source_owner(db, source)
    from apps.api.services.cash_ledger import seed
    seed(db, tenant)
    finance_sources.enqueue(db, source, 'initial:' + str(source.version))
    log(db, user, 'finance.source_configured', {'source_id': source.id, 'version': source.version, 'enabled': False,
        'service_owned': True, 'reason': SERVICE_GRANT_REF})
    db.commit()
    print(json.dumps({'created': source.id}, ensure_ascii=False))
    return source


def sync(engine, args):
    if not args.apply:
        print('dry run: would process queued jobs for', args.source); return
    with Session(engine) as db:
        source = finance_sources.owned(db, args.tenant, args.source, lock=True)
        source_owner(db, source)
        finance_sources.enqueue(db, source)
        db.commit()
    lease = jobs.claim_job(engine, source_id=args.source, tenant=args.tenant)
    print(json.dumps(jobs.process_one(engine, lease) if lease else {'state': 'busy'}, ensure_ascii=False))


def accept(db, args):
    source = finance_sources.owned(db, args.tenant, args.source, lock=True)
    source_owner(db, source)
    if not source.latest_run_id: raise ValueError('Сначала выполните синхронизацию')
    run = db.get(Run, source.latest_run_id)
    with worker_scope(source) as user:
        if source.configuration.get('profile') == 'unit_economics_v1':
            from apps.api.services import unit_sync
            preview = unit_sync.preview(db, source, run.snapshot['parsed'])
        else: preview = review.build_preview(db, source, run.snapshot['parsed'])
    rows = preview['rows']
    stats = Counter((r['action'], r.get('reason')) for r in rows)
    clean = [r['id'] for r in rows if r.get('selected_default') or (args.include_changed and r['action'] == 'changed' and r.get('can_apply'))]
    print(json.dumps({'run': run.id, 'summary': run.summary, 'rows': len(rows), 'by_action_reason': {f'{a}/{b}': n for (a, b), n in stats.items()},
        'clean_selected': len(clean)}, ensure_ascii=False, indent=1))
    if args.show:
        for r in rows[:args.show]:
            print(json.dumps({k: r.get(k) for k in ('action', 'reason', 'target_type')} | {'after': {k: (r.get('after') or {}).get(k) for k in ('day', 'account', 'direction', 'amount', 'category', 'counterparty')}}, ensure_ascii=False, default=str))
    if not args.apply:
        return
    body = review.Apply(source_version=source.version, preview_hash=preview['preview_hash'], selected_rows=clean, activate=args.activate, request_key=uuid4()) if hasattr(review, 'Apply') else None
    if body is None:
        from apps.api.domains.finance_sources import Apply
        body = Apply(source_version=source.version, preview_hash=preview['preview_hash'], selected_rows=clean, activate=args.activate, request_key=uuid4())
    with worker_scope(source) as user:
        result = review.apply(db, user, run.id, body)
    db.commit()
    print(json.dumps({'applied': result}, ensure_ascii=False, default=str, indent=1))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('connect'); c.add_argument('--tenant', required=True); c.add_argument('--url'); c.add_argument('--name')
    c.add_argument('--profile', choices=['team_finance_v1', 'unit_economics_v1'], default='team_finance_v1'); c.add_argument('--drive-id')
    c.add_argument('--sheets', nargs='+', default=['затраты факт']); c.add_argument('--hour', type=int, choices=range(24), default=3); c.add_argument('--minute', type=int, choices=range(60))
    c.add_argument('--legacy-import'); c.add_argument('--apply', action='store_true')
    s = sub.add_parser('sync'); s.add_argument('--tenant', required=True); s.add_argument('--source', required=True); s.add_argument('--apply', action='store_true')
    a = sub.add_parser('accept'); a.add_argument('--tenant', required=True); a.add_argument('--source', required=True); a.add_argument('--activate', action='store_true')
    a.add_argument('--show', type=int, default=0); a.add_argument('--include-changed', action='store_true'); a.add_argument('--apply', action='store_true')
    args = p.parse_args()
    engine = create_engine(os.environ['DATABASE_URL'])
    if args.cmd == 'sync':
        return sync(engine, args)
    with Session(engine) as db:
        if args.cmd == 'connect': connect(db, args)
        else: accept(db, args)


if __name__ == '__main__':
    main()
