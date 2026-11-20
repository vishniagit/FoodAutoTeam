from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from apps.api.ai_table_models import AITable, AITableColumn, AITableRow
from apps.api.automation_models import Automation, AutomationRun
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceJob, MarketplaceStream
from apps.api.models import Task, now
from apps.api.mp_action_models import MPAction
from apps.api.report_models import FactSKUDay
from apps.api.security import actor
from apps.api.services import attention_rules, dd2_attention
from apps.api.workspace_models import Review
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401
from test_platform_v3_explain import explain

PERIOD = '2026-10'


def descend(client, source, metric, filters, result):
    path = []
    while result['breakdown']:
        breakdown = result['breakdown']
        item = breakdown['items'][0]
        path.append({'dimension': breakdown['dimension'], 'key': item['key']})
        result = explain(client, source, metric, filters=filters, path=path)
    return result


def test_abc_exact_revenue_rank_and_fact_rows(client, engine, populated):
    with Session(engine) as db, db.begin():
        db.execute(update(FactSKUDay).where(FactSKUDay.tenant_id == 'pa1', FactSKUDay.grain == 'offer',
            FactSKUDay.provider == 'wb', FactSKUDay.day.between(date(2026, 10, 1), date(2026, 10, 31)))
            .values(profit_known=Decimal('-7.01')))
    screen = client.get(f'/v3/sales/abc?period={PERIOD}&provider=wb').json()
    sku = next(r for r in screen['items'] if r['id'] == 'sku')
    filters = {'view': 'abc', 'provider': 'wb', 'sku': 'sku'}
    revenue = explain(client, 'sales_analysis', 'revenue', filters=filters)
    assert revenue['value'] == sku['revenue']['value']
    assert Decimal(revenue['value']) == sum(Decimal(row['value']) for row in revenue['rows']['items'])
    assert sku['attention']['rule'] == revenue['attention'][0]['rule'] == 'profit'
    assert descend(client, 'sales_analysis', 'revenue', filters, revenue)['rows']['total'] == 1
    rank = explain(client, 'sales_analysis', 'share', filters=filters)
    assert rank['value'] == sku['share']['value']
    assert [Decimal(fact['value']) if fact['value'] is not None else None for fact in rank['facts'][:3]] == [100, 0, 100]
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    explain(client, 'sales_analysis', 'share', filters=filters, status=403)
    explain(client, 'sales_analysis', 'variation', filters={**filters, 'sku': 'secret'}, status=404)


def test_within_one_workday_uses_organization_calendar():
    from apps.api.domains.business_calendar import CalendarSettings
    settings = attention_rules.Thresholds(version=0, rules=attention_rules.DEFAULTS.copy())
    friday = datetime(2026, 11, 20, 16, 30, tzinfo=timezone.utc)
    calendar = CalendarSettings(version=0, timezone='UTC').model_dump()
    near = {'status': 'open', 'due_at': datetime(2026, 11, 23, 10, tzinfo=timezone.utc)}
    assert dd2_attention.deadline(settings, near, friday, calendar).level == 'serious'
    assert dd2_attention.deadline(settings, dict(near, status='done'), friday, calendar) is None
    assert dd2_attention.deadline(settings, dict(near, due_at=friday - timedelta(seconds=1)), friday, calendar).level == 'critical'
    assert dd2_attention.deadline(settings, dict(near, due_at=friday + timedelta(days=10)), friday, calendar) is None


def test_tasks_content_feedback_and_role_groups(client, engine, populated):
    with Session(engine) as db, db.begin():
        task = db.get(Task, 'task')
        task.due_at = now() - timedelta(days=1)
        db.add(MPAction(id='test-content', tenant_id='pa1', provider='wb', kind='card_update', subject='1',
                        status='draft', created_by='person', preview={}, payload={'factory': {'sku_id': 'sku', 'form': {'title': 'Материалы'}}}))
        for review in db.scalars(select(Review).where(Review.tenant_id == 'pa1')):
            review.channel = 'WB'
            review.created_at = now() - timedelta(days=8)
    sources = [
        ('tasks', {'status': 'active'}, '/v3/tasks', 'task_deadline'),
        ('content_queue', {}, '/v3/factory/queue', 'content_missing'),
        ('feedback', {}, '/v3/feedback', 'feedback_unanswered'),
        ('role_people', {'role': 'marketplace_manager'}, '/v3/settings/roles/marketplace_manager', None),
    ]
    for source, filters, route, rule in sources:
        screen = client.get(route)
        assert screen.status_code == 200, screen.text
        data = explain(client, source, 'count', filters=filters)
        payload = screen.json()
        assert int(data['value']) == (payload['people_count'] if source == 'role_people'
                                      else payload.get('total', len(payload['items'])))
        assert data['breakdown'], (source, data)
        for item in data['breakdown']['items']:
            assert item['value'] is not None
        assert descend(client, source, 'count', filters, data)['rows']['total'] >= 1
        if rule:
            assert data['attention'][0]['rule'] == rule
    explain(client, 'feedback', 'count', filters={'record_id': 'review:foreign'}, status=404)


def test_sync_and_action_counts_follow_visible_journals(client, engine, populated):
    with Session(engine) as db, db.begin():
        db.add(MarketplaceStream(id='test-stream', tenant_id='pa1', account_id='wb', kind='sales', enabled=True,
                                 interval_minutes=60, last_success_at=now() - timedelta(days=5)))
        db.add(MarketplaceJob(id='test-run', tenant_id='pa1', account_id='wb', stream_id='test-stream',
                              kind='sales', status='failed', since=date(2026, 10, 1), until=date(2026, 10, 31), next_attempt_at=now()))
        action = db.scalar(select(MPAction).where(MPAction.tenant_id == 'pa1'))
        action.kind = 'price'
        action.status = 'verify_failed'
        db.add(Automation(id='auto', tenant_id='pa1', name='Правило', trigger='task.created', active=True,
                          conditions=[], actions=[], created_by='person', run_count=1))
        db.add(AutomationRun(tenant_id='pa1', automation_id='auto', event_key='evt', status='done', detail={}))
    sync = explain(client, 'synchronizations', 'count')
    assert sync['attention'][0]['rule'] == 'stale' and sync['freshness'][0]['updated_at']
    explanation = explain(client, 'synchronizations', 'count', filters={'view': 'runs', 'stream': 'sales'})
    assert explanation['attention'][0]['rule'] == 'processing_error'
    leaf = descend(client, 'synchronizations', 'count', {'view': 'runs', 'stream': 'sales'}, explanation)
    assert leaf['rows']['items'][0]['key'] == 'test-run'
    decisions = explain(client, 'work_queue', 'count', filters={'view': 'decisions'})
    assert decisions['value'] == '1' and decisions['attention'][0]['rule'] == 'processing_error'
    runs = explain(client, 'work_queue', 'count', filters={'view': 'automations', 'rule_id': 'auto', 'status': 'done'})
    assert runs['value'] == '1'
    app.dependency_overrides[actor] = lambda: user('buyer')
    explain(client, 'work_queue', 'count', filters={'view': 'automations'}, status=403)


def seed_tables(engine):
    with Session(engine) as db, db.begin():
        db.add(AITable(id='dd2b-table', tenant_id='pa1', name='Группы пробных заказов', owner='person',
                       source_kind='user', acl={'read': ['head', 'marketplace_manager', 'designer'], 'write': []}))
        for index, (key, title, kind) in enumerate([('group', 'Группа', 'text'), ('region', 'Регион', 'text'),
                                                    ('price', 'Заказ', 'money'), ('salary', 'Данные финансов', 'money')]):
            db.add(AITableColumn(tenant_id='pa1', table_id='dd2b-table', key=key, title=title, type=kind, position=index,
                config={'data_class': 'finance'} if key == 'salary' else {}))
        for index, (group, region, price) in enumerate([('А', 'Восток', 10123), ('А', 'Запад', 10277),
                                                      ('Б', 'Запад', 400), ('Б', 'Восток', None)]):
            db.add(AITableRow(id=f'dd2b-row-{index}', tenant_id='pa1', table_id='dd2b-table', position=index,
                               created_by='person', updated_by='person', cells={'group': group, 'region': region, 'price': price, 'salary': 98765}))


def test_two_table_groups_and_money_reconcile_with_visible_view(client, engine):
    seed_tables(engine)
    options = {'table_id': 'dd2b-table', 'group_by': ['group', 'region'], 'operation': 'sum', 'column': 'price'}
    screen = client.get('/v3/tables/dd2b-table/summary?group_by=group').json()
    data = explain(client, 'ai_table', 'aggregate', filters=options)
    assert Decimal(data['value']) * 100 == Decimal(screen['columns']['price']['sum'])
    assert data['gaps'][0]['text'] == 'У 1 позиций сумма не определена'
    assert data['breakdown']['items'][0]['key'] == '"А"'
    assert descend(client, 'ai_table', 'aggregate', options, data)['rows']['items'][0]['key'] == 'dd2b-row-0'
    app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='manager')
    explain(client, 'ai_table', 'aggregate', filters={**options, 'column': 'salary'}, status=403)
    explain(client, 'ai_table', 'aggregate', filters={**options, 'group_by': ['salary']}, status=403)
    assert client.get('/v3/tables/dd2b-table/summary').json()['columns']['salary'] == {
        'count': 0, 'sum': None, 'avg': None,
    }
    app.dependency_overrides[actor] = lambda: user('head', 'other')
    explain(client, 'ai_table', 'aggregate', filters=options, status=404)


@pytest.mark.parametrize('role,source,filters', [
    ('designer', 'sales_analysis', {'view': 'buyouts'}),
    ('marketplace_manager', 'role_people', {}),
    ('buyer', 'content_queue', {}),
])
def test_source_permissions(client, role, source, filters):
    app.dependency_overrides[actor] = lambda: user(role)
    explain(client, source, 'buyout' if source == 'sales_analysis' else 'count', filters=filters, status=403)


def test_buyout_counts_reconcile_with_the_same_cohort(client, populated, monkeypatch):
    from apps.api.services import platform_core, platform_sales_ui

    def funnel(*args, **kwargs):
        counters = {'orderCount': platform_core.measure(40), 'buyoutCount': platform_core.measure(27)}
        return {'current': counters, 'items': [{'id': 'sku', 'current': counters}]}

    monkeypatch.setattr(platform_sales_ui, 'funnel', funnel)
    data = client.get('/v3/sales/buyouts?period=2026-10&provider=wb').json()
    filters = {'view': 'buyouts', 'sku': 'sku', 'provider': 'wb'}
    explained = explain(client, 'sales_analysis', 'buyout', filters=filters)
    assert data['items'][0]['buyout'] == explained['value'] == '67.50'
    original = descend(client, 'sales_analysis', 'buyout', filters, explained)
    assert {r['key']: Decimal(r['value']) for r in original['rows']['items']} == {'sales': 27, 'orders': 40}


def test_distinct_price_steps_and_units_changes(client, populated, monkeypatch):
    from apps.api.services import price_effect_v2
    from apps.api.services.sales_coverage import SalesCoverage
    periods = [(100, 200)] * 5 + [(125, 100)] * 4 + [(150, 60)] * 4
    data = [[Decimal(units), Decimal(price * units), Decimal((price - 5) * units)] for price, units in periods]
    start = date(2026, 8, 27)
    monkeypatch.setattr(price_effect_v2, 'weekly', lambda *a, **kw: ({('sku', 'wb'): data}, start))
    monkeypatch.setattr(price_effect_v2, 'market_weeks', lambda *a, **kw: {'wb': [r[1] for r in data]})
    monkeypatch.setattr(SalesCoverage, 'complete', lambda *a, **kw: True)
    sku = {'provider': 'wb', 'sku': 'sku'}
    effects = client.get('/v3/sales/prices?period=2026-10&provider=wb').json()['effects']
    assert len(effects) == 2
    for effect in effects:
        result = explain(client, 'sales_analysis', 'units_change', filters={'view': 'price_effect', **sku, 'day': effect['day']})
        assert Decimal(result['value']) == Decimal(effect['units_change']['value'])
        terms = [Decimal(t['value']) for t in result['formula']]
        assert (terms[0] / terms[1] * terms[2]).quantize(Decimal('.1')) == Decimal(result['value'])
        assert result['attention'][0]['rule'] == 'sales_drop'
    screen = client.get('/v3/sales/elasticity?period=2026-10&provider=wb').json()
    explanation = explain(client, 'sales_analysis', 'elasticity', filters={'view': 'elasticity', **sku})
    assert explanation['value'] == screen['items'][0]['elasticity']
    assert explanation['rows']['total'] == 4


def test_saved_view_hides_columns_and_explicit_filters_override_it(client, engine):
    from apps.api.ai_table_models import AITableView
    seed_tables(engine)
    with Session(engine) as db, db.begin():
        db.add(AITableView(id='saved', tenant_id='pa1', table_id='dd2b-table', name='Только группа А',
            filters=[{'key': 'group', 'op': 'eq', 'value': 'А'}], group_by='group', hidden_columns=['price']))
    options = {'table_id': 'dd2b-table', 'view_id': 'saved'}
    saved = explain(client, 'ai_table', 'aggregate', filters=options)
    assert saved['value'] == '2'
    current = explain(client, 'ai_table', 'aggregate', filters={**options, 'filters': [], 'group_by': []})
    assert current['value'] == '4' and current['rows']['total'] == 4
    explain(client, 'ai_table', 'aggregate', filters={**options, 'column': 'price', 'operation': 'sum'}, status=403)


def test_empty_explanation_reports_a_gap_and_forbids_other_tenants(client):
    empty = explain(client, 'tasks', 'count')
    assert empty['value'] == '0' and empty['gaps']
    assert empty['breakdown'] is None
    explain(client, 'tasks', 'count', filters={'tenant_id': 'foreign'}, status=404)
    explain(client, 'synchronizations', 'count', filters={'view': 'linked_runs', 'stream': 'unknown'}, status=403)


def test_stored_signal_keeps_its_rule_and_respects_disabled_threshold():
    settings = attention_rules.Thresholds(version=0, rules=attention_rules.DEFAULTS.copy())
    source = {'kind': 'stock_coverage', 'state': 'risk', 'cover_days': '2', 'lead_days': '5'}
    warning = dd2_attention.sales_signal(settings, source)
    assert (warning.level, warning.threshold, warning.actual) == ('serious', 5, 2)
    settings.rules['stock'] = attention_rules.Threshold(enabled=False, serious=0, critical=0)
    assert dd2_attention.sales_signal(settings, source) is None
    protected = {'kind': 'advertising_drr', 'state': 'risk', 'max_drr_pct': None}
    assert dd2_attention.sales_signal(settings, protected) is None


def test_editor_count_uses_the_same_page_and_publication_status(client, engine, populated):
    from apps.api.workspace_models import DesignProject
    with Session(engine) as db, db.begin():
        for identity, sku, tenant in [('editor-probe', 'sku', 'pa1'), ('editor-secret', 'secret', 'other')]:
            db.add(DesignProject(id=identity, tenant_id=tenant, sku_id=sku, preset_id='', source_asset_id='',
                                 result_asset_id='', title='Макет пробной карточки', brief='',
                                 settings={'editor': {'schema_version': 1, 'template': 'blank'}}))
    app.dependency_overrides[actor] = lambda: user('designer')
    visible = client.get('/v3/editor/projects?limit=8').json()['items']
    filters = {'view': 'editor', 'limit': 8}
    root = explain(client, 'content_queue', 'count', filters=filters)
    assert len(visible) == int(root['value']) == 1
    leaf = descend(client, 'content_queue', 'count', filters, root)
    assert leaf['rows']['items'][0]['key'] == 'editor-probe'


def test_action_leaf_reports_confirmation_and_readback(client, engine, populated):
    with Session(engine) as db, db.begin():
        action = db.scalar(select(MPAction).where(MPAction.tenant_id == 'pa1'))
        action.kind = 'price'
        action.confirmed_at = now()
        action.status = 'dry_run_ok'
        identity = action.id
    filters = {'view': 'decisions', 'record_id': identity}
    result = explain(client, 'work_queue', 'count', filters=filters)
    leaf = descend(client, 'work_queue', 'count', filters, result)
    assert [fact['value'] for fact in leaf['facts']] == ['1', '0', '0']
    assert 'Сухой прогон' in leaf['gaps'][0]['text']


def test_deadline_of_feedback_obeys_the_enabled_rule():
    settings = attention_rules.Thresholds(version=0, rules=attention_rules.DEFAULTS.copy())
    instant = now()
    row = {'status': 'new', 'answered': False, 'created_at': instant-timedelta(days=1),
           'deadline': instant-timedelta(minutes=90), 'overdue': True}
    warning = dd2_attention.feedback(settings, row, instant)
    assert warning.level == 'critical' and warning.rule == 'feedback_unanswered'
    settings.rules['feedback_unanswered'] = attention_rules.Threshold(enabled=False)
    assert dd2_attention.feedback(settings, row, instant) is None



def test_historical_sync_run_does_not_require_an_active_stream(client, populated):
    filters = {'view': 'runs', 'record_id': 'catalog-job'}
    root = explain(client, 'synchronizations', 'count', filters=filters)
    assert root['value'] == '1'
    leaf = descend(client, 'synchronizations', 'count', filters, root)
    assert leaf['rows']['items'][0]['key'] == 'catalog-job'
