"""AI job runner: a separate process so minute-long model runs never hold up the
main worker cycle. Two jobs at a time; idle polls every few seconds. With
DISCOVERY_PROVIDER=codex it also runs the research queue, one search at a time.

    python -m apps.worker.ai_jobs
"""
import asyncio
import logging
import os
import time
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from apps.api.database import require_current_schema
from apps.api.services import ai_jobs, ai_table_ai, ai_table_sync, discovery
from apps.api.services.ai_codex import CodexProvider

log = logging.getLogger('slimteam.ai_jobs')


def table_tick(sessions):
    """AI tables: start deferred batches whose day has come; finish cells whose job ended without them;
    refresh daily source tables once a Moscow day (T24, with auto-run of AI on new rows when a table asks for it)."""
    with sessions() as db:
        ai_table_ai.sweep_orphans(db)
        released = ai_table_ai.release_deferred(db)
    with sessions() as db:
        ai_table_sync.due(db)
    return released


async def loop(sessions, providers, slots=2, idle=3.0, stop=None, research_every=30.0, tables_every=60.0):
    running: set[asyncio.Task] = set()
    research, last_research, last_tables = None, 0.0, 0.0
    while not (stop and stop.is_set()):
        if time.monotonic() - last_tables >= tables_every:
            last_tables = time.monotonic()
            try: await asyncio.to_thread(table_tick, sessions)
            except Exception as error: log.error('ai tables tick failed: %s', type(error).__name__)
        # tick() is synchronous (it runs Codex on its own event loop), so it gets a thread.
        if discovery.provider_kind() == 'codex' and (research is None or research.done()) and time.monotonic() - last_research >= research_every:
            last_research = time.monotonic()
            research = asyncio.create_task(asyncio.to_thread(discovery.tick, sessions.kw['bind']))
            research.add_done_callback(lambda t: t.exception() and log.error('discovery failed: %s', type(t.exception()).__name__))
        while len(running) < slots:
            with sessions() as db:
                job_id = ai_jobs.claim(db)
            if job_id is None: break
            task = asyncio.create_task(ai_jobs.run(sessions, providers, job_id))
            running.add(task); task.add_done_callback(running.discard)
            task.add_done_callback(lambda t: t.exception() and log.error('ai job failed: %s', type(t.exception()).__name__))
        await asyncio.sleep(idle)
    if research: running.add(research)
    if running: await asyncio.gather(*running, return_exceptions=True)


def main():
    logging.basicConfig(level=logging.INFO)
    engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)
    require_current_schema(engine)
    asyncio.run(loop(sessionmaker(bind=engine), {'codex': CodexProvider()}, slots=max(1, int(os.getenv('AI_JOBS_SLOTS', '2')))))


if __name__ == '__main__':
    main()
