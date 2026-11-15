"""Standalone local-only projection worker (never runs marketplace stages)."""
import argparse
import logging
import os
import signal
from threading import Event

from sqlalchemy import create_engine
from apps.api.database import require_current_schema
from apps.api.services.platform_snapshots import tick


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--months', help='Additional historical warm-up, comma-separated YYYY-MM')
    args = parser.parse_args()
    engine = create_engine(os.environ['DATABASE_URL'], pool_size=4, max_overflow=0, pool_pre_ping=True)
    require_current_schema(engine)
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    logging.basicConfig(level=logging.INFO)
    try:
        while not stop.is_set():
            result = tick(engine, months=args.months.split(',') if args.months else None)
            logging.info('Platform snapshots: %s', result)
            if args.once:
                if result['failed']:
                    raise SystemExit(1)
                break
            stop.wait(15)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
