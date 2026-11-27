"""One bounded cron cycle, sharing durable leases with the regular worker."""
import argparse
import json
import os
import sys
from datetime import timedelta
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session
from apps.api.database import require_current_schema
from apps.api.models import Audit, now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplacePage as Page
from apps.api.connectors.marketplace_sales import configured
from apps.api.connectors.marketplace_work import CONTRACTS, request_interval
from apps.api.connectors.ozon_readonly import FIRST_CAPTURE_REQUIRED
from apps.api.services import marketplace_work as work


OPT_IN = {'search_queries'}


def enable_schedules(engine):
    tenant = work.configured_tenant()
    if not tenant: raise ValueError('MARKETPLACE_TENANT_ID is required')
    paused = {item.strip() for item in os.environ.get('MARKETPLACE_PAUSED_STREAMS', '').split(',') if item.strip()}
    with Session(engine) as db:
        accounts = work.ensure_accounts(db, tenant)
        for account in accounts:
            if not configured(account.provider): continue
            for stream in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id == account.id)):
                # A missing contract or seller capability never enables a schedule.
                if (account.provider, stream.kind) not in CONTRACTS: continue
                if account.provider == 'ozon' and stream.kind in FIRST_CAPTURE_REQUIRED and (not stream.last_success_at or stream.error): continue
                if account.provider == 'ym' and stream.kind in ('sales','finance','funnel','payments','ads','promos','reviews','questions') and (not stream.last_success_at or stream.error):
                    checked = db.scalar(select(Job).where(Job.tenant_id == tenant, Job.stream_id == stream.id, Job.status == 'done').order_by(Job.updated_at.desc()).limit(1))
                    if not checked or checked.result.get('coverage_scope') != 'partial': continue
                # The owner pauses a stream (e.g. wb:finance until the key gets
                # the Finance category); enabling must not switch it back on.
                if f'{account.provider}:{stream.kind}' in paused: continue
                # Opt-in streams (WB search queries need the «Джем» subscription)
                # and streams a person switched off are never switched back on here.
                if stream.kind in OPT_IN: continue
                if not stream.enabled and stream.version > 1: continue
                seconds = request_interval(account.provider, stream.kind)
                minutes = max(1440 if account.provider == 'ym' and stream.kind in ('funnel','payments','ads','promos','reviews','questions') else work.KINDS[stream.kind], (seconds+59)//60)
                # Pacing applies to manual captures and cron equally. Restore it
                # from the latest saved page when upgrading an existing queue.
                observed = db.scalar(select(Page.created_at).join(Job, Page.job_id == Job.id).where(
                    Page.tenant_id == tenant, Job.stream_id == stream.id).order_by(Page.created_at.desc()).limit(1))
                if observed:
                    deadline = work.instant(observed)+timedelta(seconds=seconds)
                    stream.next_request_at = max(work.instant(stream.next_request_at), deadline) if stream.next_request_at else deadline
                failed = db.scalar(select(Job).where(Job.tenant_id == tenant, Job.stream_id == stream.id,
                    Job.status == 'failed').order_by(Job.updated_at.desc()).limit(1))
                due = now()
                if failed and stream.error and ('Ключ отклонён' in stream.error or 'Метод площадки недоступен' in stream.error):
                    due = max(due, work.instant(failed.updated_at)+timedelta(days=1))
                if not stream.enabled or stream.interval_minutes != minutes:
                    stream.enabled, stream.interval_minutes = True, minutes
                    stream.next_run_at = due
                    stream.version += 1
                    db.add(Audit(tenant_id=tenant, actor='system:marketplace-cron', action='marketplace.stream_configured',
                        detail={'stream_id': stream.id, 'enabled': True, 'interval_minutes': minutes}))
                if stream.next_request_at:
                    db.execute(update(Job).where(Job.tenant_id == tenant, Job.stream_id == stream.id,
                        Job.status.in_(work.ACTIVE), Job.next_attempt_at < stream.next_request_at).values(next_attempt_at=stream.next_request_at))
        db.commit()


def status(engine):
    tenant = work.configured_tenant()
    with Session(engine) as db:
        result = []
        for stream, account in db.execute(select(Stream, Account).join(Account, Stream.account_id == Account.id).where(Stream.tenant_id == tenant)):
            jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.stream_id == stream.id)).all()
            today = work.legacy.today()
            covered = sum(work.coverage(jobs, today-timedelta(days=i), today-timedelta(days=i)) for i in range(90)) if stream.kind in ('sales','finance') else None
            active = next((job for job in jobs if job.status in work.ACTIVE), None)
            result.append({'provider': account.provider, 'kind': stream.kind, 'enabled': stream.enabled,
                'interval_minutes': stream.interval_minutes, 'next_run_at': work.instant(stream.next_run_at),
                'next_request_at': work.instant(stream.next_request_at), 'last_success_at': work.instant(stream.last_success_at),
                'covered_days_of_90': covered, 'error': stream.error,
                'active_job': work.public_job(active) if active else None})
        return {'tenant': tenant, 'streams': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('enable','tick','status'), nargs='?', default='tick')
    args = parser.parse_args()
    engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)
    try:
        # Unrelated pending migrations must not stop existing capture streams.
        # Missing capture tables or columns still fail in the operation itself.
        try: require_current_schema(engine)
        except RuntimeError as error:
            print(json.dumps({'warning': str(error)}, ensure_ascii=False), file=sys.stderr)
        if args.operation == 'enable':
            enable_schedules(engine)
            result = status(engine)
        elif args.operation == 'status': result = status(engine)
        else: result = work.tick(engine)
        print(json.dumps(result, ensure_ascii=False, default=lambda value: value.isoformat()))
    finally: engine.dispose()


if __name__ == '__main__': main()
