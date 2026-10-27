"""AI job runner: a separate process so minute-long model runs never hold up the
main worker cycle. Two jobs at a time; idle polls every few seconds.

    python -m apps.worker.ai_jobs
"""
import asyncio
import logging
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from apps.api.database import require_current_schema
from apps.api.services import ai_jobs
from apps.api.services.ai_codex import CodexProvider

log = logging.getLogger('slimteam.ai_jobs')


async def loop(sessions, providers, slots=2, idle=3.0, stop=None):
    running: set[asyncio.Task] = set()
    while not (stop and stop.is_set()):
        while len(running) < slots:
            with sessions() as db:
                job_id = ai_jobs.claim(db)
            if job_id is None: break
            task = asyncio.create_task(ai_jobs.run(sessions, providers, job_id))
            running.add(task); task.add_done_callback(running.discard)
            task.add_done_callback(lambda t: t.exception() and log.error('ai job failed: %s', type(t.exception()).__name__))
        await asyncio.sleep(idle)
    if running: await asyncio.gather(*running, return_exceptions=True)


def main():
    logging.basicConfig(level=logging.INFO)
    engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)
    require_current_schema(engine)
    asyncio.run(loop(sessionmaker(bind=engine), {'codex': CodexProvider()}))


if __name__ == '__main__':
    main()
