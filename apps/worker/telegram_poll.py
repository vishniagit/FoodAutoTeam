"""Independent opt-in Telegram poller. Never run it in API processes."""
import logging
import os
import signal
from threading import Event
from sqlalchemy import create_engine
from apps.api.database import require_current_schema
from apps.api.services.telegram_report_bot import tick


def main():
    engine = create_engine(os.environ['DATABASE_URL'], pool_size=1, max_overflow=0, pool_pre_ping=True)
    require_current_schema(engine)
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    try:
        while not stop.is_set():
            try:
                result = tick(engine)
                delay = max(1, min(60, result.get('retry_after_seconds', 1)))
            except Exception:
                logging.warning('Telegram polling failed; retry scheduled')
                delay = 15
            stop.wait(delay)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
