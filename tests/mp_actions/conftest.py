"""P7 tests have no outbound sockets, regardless of accidental runtime flags."""
import socket
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from apps.api.models import Audit, Base
from apps.api.mp_action_models import MPAction, MPActionLane, MPCategory, MPAttribute, MPAttributeValue
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceStream, MarketplaceJob
from sqlalchemy.orm import Session
from apps.api.security import actor


@pytest.fixture(autouse=True)
def no_marketplace_network(monkeypatch):
    real_resolve = socket.getaddrinfo
    real_connect = socket.socket.connect
    def resolve(host, *args, **kwargs):
        if host not in ('127.0.0.1', 'localhost', '::1', None):
            raise AssertionError('P7 forbids outbound DNS: ' + str(host))
        return real_resolve(host, *args, **kwargs)
    def connect(sock, address):
        if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
            raise AssertionError('P7 forbids outbound sockets: ' + str(address[0]))
        return real_connect(sock, address)
    monkeypatch.setattr(socket, 'getaddrinfo', resolve)
    monkeypatch.setattr(socket.socket, 'connect', connect)
    for key in ('AUTOPILOT_LIVE_WRITES', 'AUTOPILOT_LIVE_KINDS', 'MP_CATALOG_SYNC_ENABLED'):
        monkeypatch.delenv(key, raising=False)
    for key, value in {'WB_API_TOKEN': 'synthetic-wb', 'OZON_CLIENT_ID': '100', 'OZON_API_KEY': 'synthetic-ozon',
                       'YANDEX_API_TOKEN': 'synthetic-ym', 'YANDEX_BUSINESS_ID': '20', 'MARKETPLACE_TENANT_ID': 'demo'}.items():
        monkeypatch.setenv(key, value)


@pytest.fixture
def engine(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'actions.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (Audit, MPAction, MPActionLane, MPCategory, MPAttribute, MPAttributeValue, MarketplaceAccount, MarketplaceStream, MarketplaceJob)])
    with Session(engine) as db:
        for provider, key in (('wb', 'primary'), ('ozon', '100'), ('ym', '20')):
            db.add(MarketplaceAccount(tenant_id='demo', provider=provider, account_key=key, label='Тест', secret_ref='env'))
        db.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine):
    from apps.api.domains.platform_v3.actions import router
    app = FastAPI()
    app.state.engine = engine
    app.state.user = {'id': 'manager', 'roles': ['marketplace_manager'], 'tenant_id': 'demo'}
    def identity():
        if app.state.user is None:
            raise HTTPException(401, 'Войдите')
        return app.state.user
    app.dependency_overrides[actor] = identity
    app.include_router(router, prefix='/v3')
    with TestClient(app) as client:
        yield client
