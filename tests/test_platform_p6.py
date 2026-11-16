"""P6 UI additions: exact server deviations, current dictionaries and private imports."""
from decimal import Decimal
from hashlib import sha256

import pytest
from sqlalchemy.orm import Session

from apps.api.opex_models import CashImport, CashPayrollGrant
from apps.api.services import platform_finance
from test_platform_ops import client, offline, seed  # noqa: F401


@pytest.mark.parametrize('path', ['/v3/finance/dictionary', '/v3/finance/imports'])
def test_p6_read_empty_normal_and_permissions(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    seed(client)
    if path.endswith('/imports'):
        with Session(client.app.state.engine) as db:
            db.add(CashImport(tenant_id='test', fingerprint='c' * 64, name='P6.xlsx', created_by='owner',
                             snapshot={'operations': [], 'issues': [], 'balances': [{'private': 'PRIVATE PAYROLL'}], 'accounts': []}))
            db.commit()
        result = client.get(path)
        assert result.json()['items'][0]['name'] == 'P6.xlsx'
        assert result.json()['items'][0]['created_at']
        assert 'PRIVATE PAYROLL' not in result.text
    assert client.get(path).status_code == 200
    client.app.state.user['roles'] = ['marketplace_manager']
    assert client.get(path).status_code == 403
    client.app.state.user['roles'] = ['designer']
    assert client.get(path).status_code == 403
    client.app.state.user = None
    assert client.get(path).status_code == 401


def test_dictionary_observes_payroll_grant_on_every_read(client):
    seed(client)
    result = client.get('/v3/finance/dictionary').json()
    assert not result['payroll_access']
    assert all(c['kind'] != 'salary' for c in result['categories'])
    with Session(client.app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='test', subject_hash=sha256(b'owner').hexdigest(), source_ref='P6-test'))
        db.commit()
    result = client.get('/v3/finance/dictionary').json()
    assert result['payroll_access']
    assert any(c['kind'] == 'salary' for c in result['categories'])


def test_row_comparison_exact_partial_zero_and_missing(client, monkeypatch):
    def month(db, user, value):
        earlier = value == '2026-09'
        return {'month': value, 'status': 'draft', 'excluded': [], 'totals': [], 'rows': [
            {'code': 'cogs', 'amount': '100.01' if earlier else '101.03', 'complete': not earlier},
            {'code': 'interest', 'amount': '0.00' if earlier else '2.00', 'complete': True},
            {'code': 'tax', 'amount': None if earlier else '9.00', 'complete': False},
        ]}
    monkeypatch.setattr(platform_finance, 'monthly', month)
    result = platform_finance.screen(None, {}, '2026-10,2026-09')['row_deviations']
    assert result[0]['amount'] == '1.02'
    assert result[0]['percent'] == platform_finance.pnl.money(Decimal('1.02') / Decimal('100.01') * 100)
    assert result[0]['complete'] is False
    assert result[1]['amount'] == '2.00' and result[1]['percent'] is None
    assert result[1]['reason'] == 'Нулевая база сравнения'
    assert result[2]['amount'] is None and result[2]['reason'] == 'Нет данных для сравнения'


def test_close_v3_is_head_only(client):
    client.app.state.user['roles'] = ['admin']
    response = client.post('/v3/pnl/2026-10/close', json={'version': 1, 'source_hash': 'a' * 64, 'reason': 'P6 test'})
    assert response.status_code == 403


def test_manual_read_never_reverts_to_an_older_snapshot(client):
    seed(client)
    first = client.get('/v3/pnl?months=2026-10').json()['months'][0]
    saved = client.put('/v3/pnl/2026-10/manual/interest', json={'version': first['version'], 'source_hash': first['source_hash'],
        'mode': 'replace', 'amount': '12.34', 'source_note': 'P6 document', 'verified': False}).json()
    current = client.get('/v3/pnl?months=2026-10').json()['months'][0]
    assert current['version'] == saved['version']
    assert next(r for r in current['rows'] if r['code'] == 'interest')['amount'] == '12.34'
    direct = client.get('/v3/pnl?months=2026-10&fresh=true').json()['months'][0]
    assert direct['totals'] == current['totals']


def test_waterfall_uses_before_tax_boundary_and_never_fills_unknowns_with_zero(client):
    seed(client)
    data = client.get('/v3/pnl?months=2026-10&fresh=true').json()['months'][0]
    total = next(t for t in data['totals'] if t['key'] == 'before_tax')
    groups = data['waterfall_groups']
    assert len(groups) == 5
    assert sum((Decimal(r['amount']) for r in groups[:-1] if r['amount'] is not None), Decimal(0)) == Decimal(total['draft_amount'])
    assert groups[-1]['amount'] == total['draft_amount']
    empty = platform_finance.waterfall_groups({'totals': [{'key': 'before_tax', 'amount': None, 'draft_amount': '0.00', 'known_count': 0, 'complete': False, 'row_codes': ['sales']}],
        'rows': [{'code':'sales', 'group':'revenue', 'amount':None, 'sign':1, 'complete':False}]})
    assert all(r['amount'] is None for r in empty)
