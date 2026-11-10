"""Dedicated Google financial link worker; long downloads never stall the shared cycle."""
import logging
import os
import signal
from threading import Event
from sqlalchemy import create_engine
from apps.api.database import require_current_schema
from apps.api.services.finance_sources_jobs import tick


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)
    require_current_schema(engine)
    stopping = Event()
    for sig in (signal.SIGINT, signal.SIGTERM): signal.signal(sig, lambda *_: stopping.set())
    try:
        while not stopping.is_set():
            try:
                result = tick(engine)
                if result['processed'] or result['failed']:
                    logging.info('Financial source jobs: processed=%s failed=%s', result['processed'], result['failed'])
            except Exception:
                # Exceptions can contain a private source URL or bank text.
                logging.error('Financial source worker failed; will retry')
            stopping.wait(15)
    finally:
        engine.dispose()


if __name__ == '__main__': main()
