"""Isolated F6b browser fixture API. Never reads a DATABASE_URL or calls a network."""
import os
import shutil
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from fastapi import Request
from sqlalchemy import create_engine
import uvicorn
from test_platform_api_core import populated, user
from apps.api.main import app
from apps.api.models import Base
from apps.api.security import actor
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics


def main():
    folder = Path('/tmp/codex-F6b-browser-api')
    if folder.exists(): shutil.rmtree(folder)
    folder.mkdir()
    engine = create_engine('sqlite:///' + str(folder / 'fixture.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    populated.__wrapped__(engine)
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()

    def identity(request: Request):
        role = request.headers.get('x-f6b-role', 'head')
        if role not in ('head', 'manager', 'designer'):
            from fastapi import HTTPException
            raise HTTPException(403, 'Неизвестная тестовая роль')
        return user('marketplace_manager' if role == 'manager' else role)

    def forbidden(*args, **kwargs):
        raise AssertionError('Outbound network is forbidden in the F6b fixture API')

    app.dependency_overrides[actor] = identity
    from apps.api.services import platform_snapshots
    platform_snapshots.current_actor = lambda *_: user()
    socket.create_connection = forbidden
    socket.socket.connect = forbidden
    os.environ['WEB_ORIGIN'] = 'http://127.0.0.1:13158'
    try:
        uvicorn.run(app, host='127.0.0.2', port=13159, access_log=False, lifespan='off', timeout_graceful_shutdown=2)
    finally:
        engine.dispose()
        shutil.rmtree(folder)


if __name__ == '__main__':
    main()
