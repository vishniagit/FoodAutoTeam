"""Readiness describes evidence; it never certifies missing external documents."""
from datetime import date, datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_api import client, login
from test_money_v2 import seed
from test_pnl import get, values, saved, transition
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceJob
from apps.api.opex_models import CashImport
from apps.api.pnl_models import PnlMonth
from apps.api.services import pnl, marketplace_normalization


def test_automatic_complete_rows_do_not_count_as_human_verification(client, monkeypatch):
    monkeypatch.setattr(pnl, 'today', lambda: date(2026, 10, 24))
    seed([], date(2026, 9, 1), date(2026, 9, 30), wb_finance=True)
    report = get(client)
    checks = report['readiness']
    assert checks['sources']['state'] == 'complete'
    assert checks['review']['state'] == 'unsaved'
    assert checks['review']['calculated_rows'] > 0
    assert checks['review']['verified_manual_rows'] == 0
    assert not checks['review']['saved']
    assert checks['reconciliation']['internal']['state'] == 'passed'
    assert checks['reconciliation']['external']['state'] == 'not_provided'
    assert checks['reconciliation']['state'] == 'pending_external'
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(PnlMonth)) == 0


def test_open_month_coverage_is_expected_partial_and_overdue_gap_is_separate(client, monkeypatch):
    monkeypatch.setattr(pnl, 'today', lambda: date(2026, 11, 9))
    seed([], date(2026, 11, 1), date(2026, 11, 8), wb_finance=True)
    login(client)
    response = client.get('/v3/finance/advanced/budget/2026-11')
    assert response.status_code == 200, response.text
    checks = response.json()['readiness']
    assert checks['period'] == {'state': 'open', 'as_of': '2026-11-09', 'expected_through': '2026-11-08'}
    assert checks['sources']['state'] == 'current_partial'
    assert not response.json()['can_close']
    with Session(app.state.engine) as db:
        ozon = db.scalar(select(MarketplaceAccount).where(MarketplaceAccount.provider == 'ozon'))
        for job in db.scalars(select(MarketplaceJob).where(MarketplaceJob.account_id == ozon.id)):
            job.until = date(2026, 11, 4)
        db.commit()
    checks = client.get('/v3/finance/advanced/budget/2026-11').json()['readiness']
    assert checks['sources']['state'] == 'delayed'
    assert next(item for item in checks['sources']['items'] if item['provider'] == 'ozon')['state'] == 'delayed'


def test_weekly_wb_finance_is_not_a_daily_source_failure(client, monkeypatch):
    monkeypatch.setattr(pnl, 'today', lambda: date(2026, 11, 9))
    seed([], date(2026, 11, 1), date(2026, 11, 8), wb_finance=True)
    with Session(app.state.engine) as db:
        wb = db.scalar(select(MarketplaceAccount).where(MarketplaceAccount.provider == 'wb'))
        for job in db.scalars(select(MarketplaceJob).where(MarketplaceJob.account_id == wb.id, MarketplaceJob.kind == 'finance')):
            job.until = date(2026, 11, 2)
        db.commit()
    login(client)
    checks = client.get('/v3/finance/advanced/budget/2026-11').json()['readiness']
    wb = next(item for item in checks['sources']['items'] if item['provider'] == 'wb')
    assert wb['state'] == 'current_partial'
    assert wb['finance_due_through'] == '2026-11-02'
    assert wb['sales_through'] == '2026-11-08'
    assert wb['sales_kind'] == 'sales'


def test_reimporting_an_old_statement_does_not_make_its_business_dates_fresh(client, monkeypatch):
    monkeypatch.setattr(pnl, 'today', lambda: date(2026, 11, 9))
    with Session(app.state.engine) as db:
        db.add(CashImport(tenant_id='demo', fingerprint='a' * 64, name='Synthetic old bank file', applied=True,
            created_by='synthetic', created_at=datetime(2026, 11, 8, tzinfo=timezone.utc),
            snapshot={'operations': [{'paid_on': '2026-10-22', 'planned': False, 'source': {}, 'direction': 'in'},
                                     {'paid_on': '2026-11-30', 'planned': True, 'source': {}, 'direction': 'in'}]}))
        db.commit()
    login(client)
    cutoff = client.get('/v3/finance/advanced/budget/2026-10').json()['readiness']['bank']
    assert cutoff['last_imported_at'].startswith('2026-11-08')
    assert cutoff['statement_last_operation_on'] == '2026-10-22'
    assert cutoff['verified_through'] is None


def test_manual_decisions_and_closed_snapshot_keep_external_reconciliation_pending(client, monkeypatch):
    monkeypatch.setattr(pnl, 'today', lambda: date(2026, 10, 24))
    report = saved(client, values(get(client)))
    assert report['readiness']['review']['verified_manual_rows'] == len(report['rows'])
    assert report['readiness']['review']['state'] == 'ready'
    assert report['readiness']['closure']['state'] == 'ready'
    closed = transition(client, 'close', report)
    assert closed.status_code == 200, closed.text
    frozen = get(client)
    checks = frozen['readiness']
    assert checks['closure']['state'] == 'closed'
    assert checks['reconciliation']['state'] == 'pending_external'
    monkeypatch.setattr(marketplace_normalization, 'status', lambda *args: (_ for _ in ()).throw(AssertionError('frozen facts must not replay')))
    monkeypatch.setattr(pnl, 'today', lambda: date(2026, 11, 9))
    again = client.get('/v3/finance/advanced/budget/2026-09').json()
    assert again['readiness'] == checks
    assert again['totals'] == frozen['totals']


def test_stale_normalization_blocks_close_even_when_internal_saved_sums_agree(client, monkeypatch):
    monkeypatch.setattr(pnl, 'today', lambda: date(2026, 10, 24))
    seed([], date(2026, 9, 1), date(2026, 9, 30), wb_finance=True)
    monkeypatch.setattr(marketplace_normalization, 'status', lambda *args: {
        'revision': 'synthetic-v2', 'checked_rows': 1, 'stale_rows': 1, 'legacy_rows': 1, 'delta': '25.00', 'errors': []})
    report = get(client)
    assert report['readiness']['sources']['state'] == 'stale_normalization'
    assert report['readiness']['reconciliation']['internal']['state'] == 'failed'
    assert report['readiness']['reconciliation']['external']['state'] == 'not_provided'
    assert any(blocker['key'] == 'normalization' for blocker in report['blockers'])
    assert not next(row for row in report['rows'] if row['code']=='sales')['complete']
    assert next(total for total in report['totals'] if total['key']=='net_revenue')['amount'] is None
    assert not report['can_close']


def test_recalculate_sales_requires_head_and_returns_checklist_without_reports(client):
    path = '/v3/pnl/2026-09/recalculate-sales'
    assert client.post(path).status_code == 401
    login(client, 'designer')
    assert client.post(path).status_code == 403
    login(client, 'head')
    response = client.post(path)
    assert response.status_code == 200, response.text
    assert len(response.json()['steps']) == 9
    assert not response.json()['can_close']


def test_recalculate_sales_replays_only_saved_realization_and_audits(client):
    from apps.api.marketplace_work_models import MarketplaceFact
    from apps.api.models import Audit
    from test_financial_verification import fixture_fact

    login(client, 'head')
    with Session(app.state.engine) as db:
        fact = fixture_fact(db)
        identity = fact.id
        db.commit()
    path = '/v3/pnl/2026-09/recalculate-sales'
    response = client.post(path)
    assert response.status_code == 200, response.text
    assert all(item['key'] != 'normalization' for step in response.json()['steps'] for item in step['sources'])
    assert client.post(path).status_code == 200
    with Session(app.state.engine) as db:
        assert db.get(MarketplaceFact, identity).amount == 130
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'finance.sales_recalculated')) == 1
