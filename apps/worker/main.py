"""Durable database-backed scheduling for internal rules and SLA alerts."""
import logging
import os
import signal
from threading import Event
from sqlalchemy import create_engine
from apps.api.database import require_current_schema
from apps.worker.cycle import run_cycle

def main():
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    engine=create_engine(os.getenv('DATABASE_URL','sqlite:///./slimteam.db'),pool_pre_ping=True)
    require_current_schema(engine)
    stopping=Event()
    for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,lambda *_:stopping.set())
    while not stopping.is_set():
        try:
            cycle=run_cycle(engine)
            result=cycle['scheduler']
            events=cycle['delivery'].get('processed',0)
            if events:logging.info('Processed domain events: %s',events)
            if result.get('runs') or result.get('alerts'):logging.info('Scheduler: %s',result)
            if cycle['errors']:logging.warning('Worker stages require retry: %s',cycle['errors'])
        except Exception:
            logging.error('Worker cycle failed; will retry')
        stopping.wait(15)
    engine.dispose()

if __name__=='__main__':main()
