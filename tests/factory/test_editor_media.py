"""Internal editor exports can be previewed but never reach a marketplace."""
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import SKU
from apps.api.mp_action_models import MPAction, MPCategory
from apps.api.services import mp_action_worker
from apps.api.connectors.mp_actions import EDITOR_PUBLICATION_NOTICE
from test_platform_editor import png, DOC
from test_factory import seed_snapshot
from conftest import form


def export(client, sku='sku'):
    project = client.post('/v3/editor/projects', json={
        'sku_id': sku, 'title': 'Экспорт P1089fix', 'document': DOC, 'preview': png(),
    })
    assert project.status_code == 201
    response = client.post('/v3/editor/projects/'+project.json()['id']+'/export', json={
        'version': 1, 'format': 'wb', 'encoding': 'png', 'quality': 1, 'image': png(),
    })
    assert response.status_code == 201
    return response.json()


@pytest.mark.parametrize('provider', ['wb', 'ozon', 'ym'])
def test_owned_export_metadata_and_dry_run_even_when_live_gate_allows(seeded, monkeypatch, provider):
    asset = export(seeded)
    with Session(seeded.app.state.engine) as db:
        category = db.scalar(select(MPCategory).where(MPCategory.provider == provider))
        category.data = {**category.data, 'source': 'marketplace'}
        db.commit()
    data = form(provider, photos=[{'url': asset['image_url'], 'width': 1, 'height': 1, 'bytes': 1}])
    checked = seeded.post('/v3/factory/products/sku/validate', json=data).json()
    assert checked['valid'], checked['errors']
    assert checked['after']['photos'][0] == {'url': asset['image_url'], 'width': 900, 'height': 1200, 'bytes': asset['bytes']}
    assert EDITOR_PUBLICATION_NOTICE in checked['warnings']
    assert not any('нет данных о размерах' in w for w in checked['warnings'])
    action = seeded.post('/v3/actions', json=checked['draft']).json()['items'][0]
    assert action['preview']['validation_errors'] == []
    assert EDITOR_PUBLICATION_NOTICE in action['preview']['validation_warnings']
    response = seeded.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1, 'reason': 'Проверены собственные изменения карточки'})
    assert response.status_code == 409 and 'PUBLIC_MEDIA_BASE_URL' in response.text
    monkeypatch.setattr(mp_action_worker, 'enabled', lambda *_: True)
    def forbidden(*args, **kwargs):
        raise AssertionError('No marketplace transport may be constructed')
    with Session(seeded.app.state.engine) as db:
        # A legacy queued action is still fenced by the worker's safety guard.
        row = db.get(MPAction, action['id'])
        row.status = 'confirmed'
        db.commit()
        assert mp_action_worker.step(db, provider, executor_factory=forbidden) == 'dry_run_ok'
        row = db.get(MPAction, action['id'])
        assert row.response == {'external_requests': 0, 'reason': EDITOR_PUBLICATION_NOTICE}
        row.status = 'running'
        db.commit()
        assert mp_action_worker.step(db, provider, executor_factory=forbidden) == 'failed'


def test_wb_card_media_is_validated_and_keeps_mixed_photo_order(seeded):
    asset = export(seeded)
    raw = {'nmID': 123, 'subjectID': 900001, 'title': 'Гранола', 'description': 'Описание', 'brand': 'Slim Team', 'vendorCode': 'P10a-1',
           'dimensions': {'length': 10, 'width': 20, 'height': 30, 'weightBrutto': .15},
           'sizes': [{'techSize': '0', 'skus': ['1234567890123']}], 'characteristics': [],
           'photos': [{'big': 'https://example.test/old.jpg'}]}
    seed_snapshot(seeded, 'wb', [raw])
    photos = [{'url': asset['image_url']}, {'url': 'https://example.test/old.jpg'}]
    checked = seeded.post('/v3/factory/products/sku/validate', json=form(mode='update', external_id='123', photos=photos)).json()
    assert checked['valid'], checked['errors']
    media = checked['media_draft']
    assert media['payload']['media'] == [p['url'] for p in photos]
    action = seeded.post('/v3/actions', json=media).json()['items'][0]
    assert action['kind'] == 'card_media' and action['preview']['validation_errors'] == []


def test_rejects_non_export_other_sku_and_other_tenant(seeded):
    c = seeded
    uploaded = c.post('/v3/editor/assets', json={'sku_id': 'sku', 'name': 'Исходник', 'rights': 'Наше фото', 'image': png()}).json()
    for url in [uploaded['image_url'], '/api/v3/editor/assets/missing/image', '/api/v3/editor/assets/x/image?public=1']:
        result = c.post('/v3/factory/products/sku/validate', json=form(photos=[{'url': url}])).json()
        assert not result['valid'] and any(e['field'] == 'photos' for e in result['errors'])
    asset = export(c)
    with Session(c.app.state.engine) as db:
        db.add(SKU(id='other', tenant_id='test', code='other', name='Другой товар', category='Еда', price=0, cost=0, stock=0))
        db.commit()
    result = c.post('/v3/factory/products/other/validate', json=form(photos=[{'url': asset['image_url']}])).json()
    assert not result['valid']
    c.app.state.user['tenant_id'] = 'other-tenant'
    assert c.get('/v3/editor/media/sku').status_code == 404
    assert c.get(asset['image_url'].removeprefix('/api')).status_code == 404
