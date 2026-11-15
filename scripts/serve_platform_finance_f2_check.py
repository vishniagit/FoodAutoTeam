"""Local F2 acceptance API on the stand; payout matching always rolls back.

Run with --stand-env /home/vishnia/Foodautoteam-stand/stand.env. Auth sessions
and read snapshots use the stand normally. Only the new payout match command
is enclosed in an outer transaction and forcibly rolled back on every exit.
No marketplace connection is permitted. No environment files are changed.
"""
import argparse
import os
from pathlib import Path
import shlex
import socket
import sys
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def load_env(path):
    result={}
    for line in Path(path).read_text().splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key,value=line.removeprefix('export ').split('=',1)
            parts=shlex.split(value,comments=True)
            result[key.strip()]=parts[0] if parts else ''
    return result


def main():
    from sqlalchemy.engine import make_url
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stand-env',required=True,type=Path)
    parser.add_argument('--stop-file',type=Path)
    args=parser.parse_args()
    values=load_env(args.stand_env)
    url=make_url(values['DATABASE_URL'])
    if (url.host,url.port,url.database)!=('127.0.0.1',5441,'slimteam_stand'):
        parser.error('Only the local 5441/slimteam_stand copy is allowed')
    if args.stop_file and not str(args.stop_file).startswith('/tmp/codex-F2-'):
        parser.error('Stop file must be inside /tmp/codex-F2-*')
    os.environ.update(values)
    os.environ.update(DATABASE_URL=url.update_query_dict({'application_name':'codex-F2-validation'}).render_as_string(hide_password=False),
                      AUTO_MIGRATE='false',DEMO_MODE='false',WEB_ORIGIN='http://127.0.0.1:13146',COOKIE_SECURE='false')
    connect=socket.socket.connect
    def local_only(sock,address):
        if isinstance(address,tuple) and address[0] not in {'127.0.0.1','127.0.0.2','::1'}:
            raise RuntimeError('F2 acceptance forbids external connections')
        return connect(sock,address)
    socket.socket.connect=local_only
    import uvicorn
    from fastapi import Request
    from sqlalchemy.orm import Session
    from apps.api.main import app
    from apps.api.security import db_session

    def validation_session(request: Request):
        if request.method=='POST' and request.url.path.startswith('/v3/finance/advanced/payouts/') and request.url.path.endswith('/match'):
            with request.app.state.engine.connect() as connection:
                driver=connection.connection.driver_connection
                transaction=connection.begin()
                try:
                    with Session(bind=connection,join_transaction_mode='create_savepoint') as db:
                        yield db
                finally:
                    try:
                        if transaction.is_active:transaction.rollback()
                    finally:
                        # Nested core services may change SQLAlchemy's savepoint
                        # bookkeeping. End the actual PostgreSQL transaction as
                        # well before returning the connection to the pool.
                        driver.rollback()
        else:
            with Session(request.app.state.engine) as db:yield db

    app.dependency_overrides[db_session]=validation_session
    @app.get('/__f2-validation',include_in_schema=False)
    def mode():return {'payout_match':'rollback','database':'stand'}
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.2',port=13147,log_level='warning',access_log=False,timeout_graceful_shutdown=5))
    if args.stop_file:
        def watch():
            while not args.stop_file.exists():time.sleep(.5)
            server.should_exit=True
        threading.Thread(target=watch,daemon=True).start()
    server.run()


if __name__=='__main__':main()
