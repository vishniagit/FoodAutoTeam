"""Build a weekly comment through the ordinary budgeted queue, without sending."""
import asyncio
from hashlib import sha256
import json
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from ..ai_job_models import AIJob
from ..models import now
from . import ai_jobs, block_ai


def comment(engine, user, report, providers=None):
    """Caller owns delivery. Failure/disabled route always leaves the report usable."""
    sessions = sessionmaker(bind=engine)
    try:
        facts = ai_jobs.week_facts(report)
        key = 'telegram-week:'+sha256(json.dumps([user['id'], facts], sort_keys=True).encode()).hexdigest()
        with sessions() as db:
            route = ai_jobs.route(db, user['tenant_id'], ai_jobs.spec('weekly_comment'))
            if route is None or not route.enabled: return None
            job = db.scalar(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.idempotency_key == key))
            if job is None:
                ctx = block_ai.save(db, user, block_ai.Context(block_id='telegram-week', title='Еженедельный отчёт',
                    period=str(report['since'])+' — '+str(report['until']), values=facts))
                job = ai_jobs.enqueue(db, user, 'weekly_comment', 'context:'+ctx['id'], key)
                job.status, job.attempts, job.lease_until = 'running', 1, now()+ai_jobs.LEASE
                ai_jobs.report_audit(db, job)
                db.commit()
            elif job.status == 'done':
                ai_jobs.visible(db, user, job.id)
                return job.result['comment']
            else:
                return None  # no blind retry after a failed/uncertain call
            identity = job.id
        if providers is None:
            from .ai_codex import CodexProvider
            providers = {'codex': CodexProvider()}
        asyncio.run(ai_jobs.run(sessions, providers, identity))
        with sessions() as db:
            job = ai_jobs.visible(db, user, identity)
            return job.result['comment'] if job.status == 'done' else None
    except Exception:
        return None
