import pytest
from sqlalchemy.orm import Session
from apps.api.domains.platform_v3.factory import router
from apps.api.domains.platform_v3.actions import router as actions
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceAccount
from test_platform_ops import client as base_client, offline  # noqa: F401
from catalog_fixture import install


@pytest.fixture
def client(base_client):
    from apps.api.domains.platform_v3.editor import router as editor
    base_client.app.include_router(router, prefix='/v3')
    base_client.app.include_router(actions, prefix='/v3')
    base_client.app.include_router(editor, prefix='/v3')
    return base_client


@pytest.fixture
def seeded(client):
    with Session(client.app.state.engine) as db:
        db.add(SKU(id='sku', tenant_id='test', code='P10a-1', name='Гранола с миндалём', category='Продукты', brand='Slim Team',
                   ean='1234567890123', stock=0, price=123, cost=20, status='active'))
        for provider in ('wb', 'ozon', 'ym'):
            db.add(MarketplaceAccount(id=provider, tenant_id='test', provider=provider, account_key='primary' if provider == 'wb' else '20', label='Тест', secret_ref='env'))
            install(db, client.app.state.user, provider)
        db.commit()
    return client


def form(provider='wb', **changes):
    return {'provider': provider, 'category_id': '900001', 'title': 'Гранола с миндалём', 'description': 'Хрустящий завтрак с миндалём.',
        'brand': 'Slim Team', 'attributes': {'9001': 'Миндаль и овсяные хлопья', '9002': '100' if provider == 'wb' else '9003'},
        'photos': [{'url': 'https://example.test/product.jpg', 'width': 1000, 'height': 1200, 'bytes': 100000}],
        'length_cm': '10', 'width_cm': '20', 'height_cm': '30', 'weight_g': '150', 'price': '123.00', **changes}
