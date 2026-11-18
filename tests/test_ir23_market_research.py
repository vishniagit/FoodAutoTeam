"""IR23: market research of an idea — schema/grounding, corrective retry, finance permissions, caps, history, migration.
SQLite only; Codex is replaced by the deterministic fake or by scripted providers."""
import asyncio
import json
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session, sessionmaker
from test_platform_new_products import client, ops_client, offline, seed, BASE  # noqa: F401
from apps.api.ai_job_models import AIJob, IdeaResearchRun
from apps.api.ai_models import AIRouteConfig, AICall
from apps.api.calculation_models import ProductCostVersion
from apps.api.models import Audit, SKU
from apps.api.report_models import FactSKUDay
from apps.api.services import ai_jobs, idea_market_research as market
from apps.api.services.ai_gateway import Gateway, GatewayRequest, ProviderFailure, ProviderResult
from apps.api.workspace_models import Employee

PAGES = [{'url': 'https://www.wildberries.ru/catalog/111/detail.aspx', 'title': 'WB'},
         {'url': 'https://www.ozon.ru/product/marmelad-222/', 'title': 'Ozon'}]


def report(**override):
    base = {
        'summary': 'Ниша растёт, цены держатся.',
        'market': {'summary': 'Покупатели ищут мармелад без сахара.', 'points': [
            {'kind': 'query', 'text': 'Запрос «мармелад без сахара» — 48200 в месяц', 'source_url': PAGES[0]['url']},
            {'kind': 'trend', 'text': 'Рост на 37 % за год', 'source_url': None}]},
        'competitors': [
            {'name': 'Мармелад А', 'brand': 'Бренд', 'marketplace': 'wb', 'price_rub': 489, 'rating': 4.8, 'reviews': 1260,
             'source_url': 'https://wildberries.ru/catalog/111/detail.aspx/'},
            {'name': 'Мармелад Б', 'marketplace': 'ozon', 'price_rub': 559, 'source_url': 'https://www.ozon.ru/product/other-999/'},
            {'name': 'Мармелад В', 'marketplace': 'ozon', 'source_url': 'https://unknown.example/x'}],
        'shelf_price': {'low_rub': 399, 'high_rub': 649, 'typical_rub': 489, 'source_urls': [PAGES[0]['url'], 'https://nope.example/']},
        'recommendation': {'price_rub': 489, 'reason': 'Рядом с лидером.'},
        'economics': {'lines': [
            {'kind': 'raw', 'label': 'Сырьё', 'amount_rub': 96, 'basis': 'market', 'source_url': PAGES[1]['url']},
            {'kind': 'commission', 'label': 'Комиссия WB', 'percent_of_price': 18.6, 'basis': 'our_data', 'source': 'структура затрат'},
            {'kind': 'logistics', 'label': 'Логистика', 'amount_rub': 77, 'basis': 'our_data', 'source': 'выдумано'},
            {'kind': 'packaging', 'label': 'Упаковка', 'amount_rub': 14, 'basis': 'market'}],
            'assumptions': ['Коллаген 15 г на упаковку']},
        'risks': [{'kind': 'claims', 'text': 'Нельзя писать «лечит»'}],
        'verdict': {'decision': 'check', 'reason': 'Проверить себестоимость.', 'next_steps': ['Шаг один', 'Шаг 2 за 9 дней', 'Шаг три']},
        'opened_pages': PAGES, 'notes': []}
    base.update(override)
    return market.MarketReport.model_validate(base, strict=True)


def test_ground_web_numbers_need_a_returned_page():
    allowed = {Decimal('18.6'), Decimal(2), Decimal(1)}
    cleaned, invented, retry = market.ground(report(), allowed)
    names = [c.name for c in cleaned.competitors]
    # Same page with www/trailing slash differences is accepted; a page the search did not return is not.
    assert names == ['Мармелад А', 'Мармелад В'] and cleaned.competitors[1].source_url is None
    assert [p.kind for p in cleaned.market.points] == ['query']  # «37 %» without a source is dropped
    labels = [l.label for l in cleaned.economics.lines]
    assert labels == ['Сырьё', 'Комиссия WB']  # our_data with a number not in facts and market without a page are dropped
    assert cleaned.shelf_price.source_urls == [PAGES[0]['url']]
    assert cleaned.recommendation.price_rub == 489  # inside the sourced range
    assert cleaned.economics.assumptions == []  # «15 г» has no source
    assert cleaned.verdict.next_steps == ['Шаг один', 'Шаг три']
    assert any('Мармелад Б' in n for n in cleaned.notes) and any('Логистика' in n for n in cleaned.notes)
    assert '559' in invented
    assert retry is True  # more than a quarter of the items lost


def test_ground_keeps_a_clean_report_and_replaces_unsourced_text():
    clean = report(competitors=[{'name': 'Мармелад А', 'marketplace': 'wb', 'price_rub': 489, 'source_url': PAGES[0]['url']}],
                   market={'summary': 'Обзор', 'points': []}, risks=[],
                   economics={'lines': [{'kind': 'raw', 'label': 'Сырьё', 'amount_rub': 96, 'basis': 'market', 'source_url': PAGES[1]['url']}], 'assumptions': []},
                   verdict={'decision': 'go', 'reason': 'Цена 489 на полке, наше сырьё 96.', 'next_steps': ['А', 'Б', 'В']})
    cleaned, invented, retry = market.ground(clean, set())
    assert not invented and not retry and not cleaned.notes
    assert cleaned.verdict.reason.startswith('Цена 489')  # numbers already shown in sourced items are allowed in the text
    mixed = clean.model_copy(update={'summary': 'Ниша растёт. Рынок 12 млрд ₽ в год.', 'economics': clean.economics.model_copy(update={'assumptions': ['Коллаген уточнить. Доза 15 г.']})})
    cleaned, invented, retry = market.ground(mixed, set())
    assert cleaned.summary == 'Ниша растёт.' and cleaned.economics.assumptions == ['Коллаген уточнить.'] and not retry
    assert '12' in invented and len(cleaned.notes) == 2
    bad = clean.model_copy(update={'summary': 'Рынок 12 млрд ₽'})
    cleaned, invented, retry = market.ground(bad, set())
    assert cleaned.summary.startswith('Краткий итог убран') and retry
    outside = clean.model_copy(update={'recommendation': market.MarketRecommendation(price_rub=999, reason='Премиум.')})
    assert market.ground(outside, set())[0].recommendation is None


def test_normalize_coerces_and_drops_broken_items():
    raw = {'summary': 'Итог', 'market': {'summary': 'Обзор', 'points': [{'kind': 'тренд', 'text': 'x'}, {'kind': 'trend', 'text': 'Рост'}]},
           'competitors': [{'name': 'Мармелад', 'price_rub': '489 ₽', 'rating': '4,8', 'reviews': '1 260', 'marketplace': 'Wildberries', 'extra': 1},
                           {'name': ''}],
           'economics': {'lines': [{'kind': 'Сырьё', 'label': 'Сырьё', 'amount_rub': '96', 'basis': 'Рынок'}]},
           'verdict': {'decision': 'GO', 'reason': 'Да', 'next_steps': ['1', '2', '3', '4']}, 'unknown': True,
           'opened_pages': [{'url': 'https://fake', 'title': 'model must not set pages'}]}
    data = market.normalize(raw)
    output = market.MarketReport.model_validate(data, strict=True)
    assert output.competitors[0].price_rub == 489.0 and output.competitors[0].rating == 4.8 and output.competitors[0].reviews == 1260
    assert output.competitors[0].marketplace == 'wb' and len(output.competitors) == 1
    assert [p.text for p in output.market.points] == ['Рост'] and output.economics.lines[0].kind == 'raw'
    assert output.economics.lines[0].basis == 'market' and output.verdict.decision == 'go' and len(output.verdict.next_steps) == 3
    assert output.opened_pages == []
    with pytest.raises(ValueError):
        market.normalize({'summary': 'нет рынка'})


def test_totals_are_computed_not_written_by_the_model():
    cleaned, _, _ = market.ground(report(), {Decimal('18.6')})
    totals = market.totals(cleaned.model_dump())
    assert totals['price'] == 489 and totals['price_basis'] == 'recommended'
    assert totals['production_cost'] == 96 and totals['percent_of_price'] == 18.6
    assert totals['full_cost'] == round(96 + 489 * .186, 2) and totals['margin_rub'] == round(489 - 96 - 489 * .186, 2)
    assert totals['break_even_price'] == round(96 / (1 - .186), 2)
    assert totals['line_rub'] == [96, round(489 * .186, 2)]


class Scripted:
    """A local provider replaying payloads; ProviderFailure entries are raised."""
    name, region = 'local_fixture', 'local'

    def __init__(self, *replies):
        self.replies, self.inputs = list(replies), []

    async def invoke(self, request, model):
        self.inputs.append(request.input_text)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception): raise reply
        return ProviderResult(payload=reply, cost=Decimal(0), tokens=1)


def gateway_setup(tmp_path, name='g', retries=1):
    from apps.api.models import Base
    engine = create_engine('sqlite:///' + str(tmp_path / (name + '.db')))
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        db.add(AIRouteConfig(tenant_id='t', task_code=market.TASK, data_class='internal', provider='local_fixture', model='local-test',
                             region='local', enabled=True, timeout_seconds=30, retries=retries, version=1))
        db.commit()
        for scope, key in (('tenant', '*'), ('task', market.TASK), ('user', ai_jobs.user_key('u'))):
            ai_jobs.ensure_budget(db, 't', scope, key)
        db.commit()
    request = GatewayRequest(task_code=market.TASK, data_class='internal', operation='complete', prompt_version='v1',
                             input_text='Факты: комиссия 18,6', estimated_cost=Decimal('0.01'), allowed_numbers={Decimal('18.6')},
                             idempotency_key='market:' + uuid4().hex)
    return sessions, request


def test_gateway_corrective_retry_and_fallback(tmp_path):
    bad = report().model_dump(mode='json')
    good = report(competitors=[{'name': 'Мармелад А', 'marketplace': 'wb', 'price_rub': 489, 'source_url': PAGES[0]['url']}],
                  market={'summary': 'Обзор', 'points': []},
                  verdict={'decision': 'check', 'reason': 'Проверить.', 'next_steps': ['Шаг один', 'Шаг два', 'Шаг три']},
                  economics={'lines': [{'kind': 'raw', 'label': 'Сырьё', 'amount_rub': 96, 'basis': 'market', 'source_url': PAGES[1]['url']}],
                             'assumptions': []}).model_dump(mode='json')
    sessions, request = gateway_setup(tmp_path)
    provider = Scripted(bad, good)
    outcome = asyncio.run(Gateway(sessions, {'local_fixture': provider}).invoke({'id': 'u', 'tenant_id': 't'}, request, market.MarketReport))
    assert outcome.output is not None and outcome.call['attempts'] == 2 and outcome.call['status'] == 'completed'
    assert 'частично отклонён' in provider.inputs[1] and 'частично отклонён' not in provider.inputs[0]
    assert [c.name for c in outcome.output.competitors] == ['Мармелад А'] and not outcome.output.notes
    # The corrective attempt fails: the cleaned first report stands instead of failing the whole research.
    sessions, request = gateway_setup(tmp_path, 'b')
    provider = Scripted(bad, ProviderFailure(Decimal(0), retryable=False))
    outcome = asyncio.run(Gateway(sessions, {'local_fixture': provider}).invoke({'id': 'u', 'tenant_id': 't'}, request, market.MarketReport))
    assert outcome.output is not None and outcome.output.notes and len(outcome.output.competitors) == 2
    # A small loss is accepted without spending a second web run.
    sessions, request = gateway_setup(tmp_path, 'c')
    small = report(market={'summary': 'Обзор', 'points': [{'kind': 'query', 'text': 'Запрос 48200', 'source_url': PAGES[0]['url']}]},
                   economics={'lines': [{'kind': 'raw', 'label': 'Сырьё', 'amount_rub': 96, 'basis': 'market', 'source_url': PAGES[1]['url']},
                                        {'kind': 'commission', 'label': 'Комиссия', 'percent_of_price': 18.6, 'basis': 'our_data'},
                                        {'kind': 'packaging', 'label': 'Упаковка', 'amount_rub': 14, 'basis': 'market', 'source_url': PAGES[1]['url']}],
                              'assumptions': []},
                   competitors=[{'name': n, 'marketplace': 'wb', 'price_rub': 400 + i, 'source_url': PAGES[0]['url']} for i, n in enumerate(('Мармелад А', 'Мармелад Б', 'Мармелад В', 'Мармелад Г'))]
                   + [{'name': 'Без ссылки', 'marketplace': 'wb', 'price_rub': 777}]).model_dump(mode='json')
    provider = Scripted(small)
    outcome = asyncio.run(Gateway(sessions, {'local_fixture': provider}).invoke({'id': 'u', 'tenant_id': 't'}, request, market.MarketReport))
    assert outcome.call['attempts'] == 1 and len(provider.inputs) == 1 and len(outcome.output.competitors) == 4
    assert any('Без ссылки' in n for n in outcome.output.notes)


def test_codex_provider_runs_web_search_and_records_pages(monkeypatch):
    from apps.api.connectors import codex_cli
    from apps.api.services import ai_codex
    from apps.api.services.ai_gateway import ATTEMPT_TIMEOUT
    calls = []
    async def run(prompt, **kwargs):
        calls.append(kwargs)
        return json.dumps(market.fake_payload(prompt), ensure_ascii=False), {'input_tokens': 5, 'output_tokens': 5}, \
            [{'url': p[0], 'title': p[1]} for p in market.FAKE_PAGES] + [{'url': market.FAKE_PAGES[0][0] + '/', 'title': 'dup'}]
    monkeypatch.setattr(codex_cli, 'run', run)
    request = GatewayRequest(task_code=market.TASK, data_class='internal', operation='complete', prompt_version='v1', input_text='x',
                             estimated_cost=Decimal('0.01'), idempotency_key='abcdefgh2')
    token = ATTEMPT_TIMEOUT.set(420.0)
    try: result = asyncio.run(ai_codex.CodexProvider().invoke(request, 'codex'))
    finally: ATTEMPT_TIMEOUT.reset(token)
    assert calls[0]['search'] is True and calls[0]['timeout'] == 405.0 and calls[0]['model'] is None
    assert len(result.payload['opened_pages']) == len(market.FAKE_PAGES)
    async def timeout(prompt, **kwargs):
        from apps.api.connectors.http import TransientError
        raise TransientError('codex_timeout')
    monkeypatch.setattr(codex_cli, 'run', timeout)
    with pytest.raises(ProviderFailure) as error: asyncio.run(ai_codex.CodexProvider().invoke(request, 'codex'))
    assert error.value.retryable  # retries only on timeout
    async def prose(prompt, **kwargs): return 'Не JSON', {}, []
    monkeypatch.setattr(codex_cli, 'run', prose)
    with pytest.raises(ProviderFailure) as error: asyncio.run(ai_codex.CodexProvider().invoke(request, 'codex'))
    assert not error.value.retryable


# ---- end to end through the API, the queue and the fake provider ----

def market_seed(client):
    seed(client)
    end = date.today() - timedelta(days=1)
    with Session(client.app.state.engine) as db:
        db.add_all([Employee(tenant_id='test', subject='pm', name='Продакт', roles=['product_manager']),
                    SKU(id='m1', tenant_id='test', code='M-1', name='Мармелад жевательный Черешня 300 грамм', category='Мармелад', stock=5, price=0, cost=184),
                    SKU(id='m2', tenant_id='test', code='M-2', name='Мармелад без сахара ассорти', category='Мармелад', stock=5, price=0, cost=0),
                    SKU(id='z1', tenant_id='test', code='Z-1', name='Зефир ваниль', category='Зефир', stock=5, price=300, cost=90),
                    ProductCostVersion(tenant_id='test', sku_id='m2', version=1, effective_on=date(2026, 10, 1), state='confirmed', unit='шт',
                                       currency='RUB', unit_cost=Decimal('171.5'), snapshot={}, lines=[], source_ref='https://docs.example · юнит, строка 7',
                                       request_key=uuid4().hex, request_hash='a' * 64, created_by='owner')])
        for offset in range(30):
            for sku, units in (('m1', 3), ('m2', 5), ('z1', 2)):
                db.add(FactSKUDay(tenant_id='test', day=end - timedelta(days=offset), provider='wb', account_id='wb', sku_id=sku, offer=sku,
                                  grain='offer', units=units, revenue=units * 450, commission=units * 84, logistics=units * 71, storage=0,
                                  ads=units * 9, cogs=units * 184))
        db.add(AIRouteConfig(tenant_id='test', task_code=market.TASK, data_class='internal', provider='local_fixture', model='local-test',
                             region='local', enabled=True, timeout_seconds=420, retries=1, version=1))
        db.commit()


def create_idea(client):
    response = client.post(BASE + '/ideas', json={'title': 'ПП-мармелад без сахара с коллагеном, 300 г', 'concept': 'Жевательный мармелад с коллагеном',
                                                  'price': '489.00', 'cost': '150.00', 'request_id': str(uuid4()),
                                                  'category': 'Мармелад', 'audience': 'Женщины 25–45, следят за питанием'})
    assert response.status_code == 201, response.text
    assert response.json()['data']['category'] == 'Мармелад'
    return response.json()['data']['id']


def work(client):
    sessions = sessionmaker(bind=client.app.state.engine)
    with sessions() as db: job = ai_jobs.claim(db)
    assert job
    asyncio.run(ai_jobs.run(sessions, {'local_fixture': market.FakeProvider()}, job))
    return job


def test_market_research_end_to_end_history_and_audit(client):
    market_seed(client); idea = create_idea(client)
    detail = client.get(BASE + '/idea/' + idea).json()['data']
    assert detail['category'] == 'Мармелад' and detail['audience'].startswith('Женщины')
    empty = client.get(BASE + '/ideas/' + idea + '/market-research').json()
    assert empty['runs'] == [] and empty['current'] is None and empty['quota']['remaining'] == 20 and empty['quota']['available']
    key = str(uuid4())
    started = client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': key})
    assert started.status_code == 202, started.text and started.json()['status'] == 'queued'
    assert client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': key}).json()['id'] == started.json()['id']
    # A second request while one is queued joins it instead of starting another web run.
    assert client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': str(uuid4())}).json()['id'] == started.json()['id']
    active = client.get(BASE + '/ideas/' + idea + '/market-research').json()
    assert active['active']['status'] == 'queued' and active['quota']['used_today'] == 1 and active['quota']['remaining'] == 19
    work(client)
    data = client.get(BASE + '/ideas/' + idea + '/market-research').json()
    current = data['current']
    assert current['status'] == 'done' and current['decision'] == 'check' and current['sources_count'] == len(market.FAKE_PAGES)
    assert current['model'] == 'local-test' and data['active'] is None
    rep = current['report']
    assert len(rep['competitors']) == 3 and any('Мармелад «Без сахара»' in n for n in rep['notes'])
    kinds = [l['kind'] for l in rep['economics']['lines']]
    assert 'logistics' in kinds and 'commission' in kinds and 'fulfillment' not in kinds  # our data kept, unsourced FF dropped
    ours = [l for l in rep['economics']['lines'] if l['basis'] == 'our_data']
    assert ours and all(l['source'] for l in ours)
    assert rep['totals']['margin_rub'] is not None and rep['totals']['break_even_price'] > 0 and not rep['economics_hidden']
    with Session(client.app.state.engine) as db:
        job = db.scalar(select(AIJob).where(AIJob.task_code == market.TASK))
        assert job.result['totals'] == rep['totals']
        assert db.scalar(select(Audit).where(Audit.action == 'idea.market_research_status', Audit.detail['status'].as_string() == 'done'))
        assert db.scalar(select(Audit).where(Audit.action == 'idea.market_research_requested'))
    # «Обновить исследование» adds a run to the history; the newest finished one is shown, any run can be opened.
    second = client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': str(uuid4())}).json()
    work(client)
    data = client.get(BASE + '/ideas/' + idea + '/market-research').json()
    assert [r['id'] for r in data['runs']][0] == second['id'] and len(data['runs']) == 2 and data['current']['id'] == second['id']
    old = client.get(BASE + '/ideas/' + idea + '/market-research', params={'run': started.json()['id']}).json()['current']
    assert old['id'] == started.json()['id'] and old['report']
    assert client.get(BASE + '/market-research/' + second['id']).json()['report']['verdict']['decision'] == 'check'
    overview = client.get(BASE + '/market-research').json()
    assert overview['recent'][0]['idea_title'].startswith('ПП-мармелад') and overview['ideas'][0]['id'] == idea
    assert client.get(BASE + '/market-research/unknown').status_code == 404


def test_facts_scope_and_finance_permissions(client):
    market_seed(client); idea = create_idea(client)
    with Session(client.app.state.engine) as db:
        head = market.source(db, {'id': 'owner', 'tenant_id': 'test', 'roles': ['head'], 'demo': False}, idea)
        manager = market.source(db, {'id': 'pm', 'tenant_id': 'test', 'roles': ['product_manager'], 'demo': False}, idea)
    names = [p['Товар'] for p in head['Наши похожие товары']]
    assert names[:2] == ['Мармелад без сахара ассорти', 'Мармелад жевательный Черешня 300 грамм'] or set(names[:2]) == {
        'Мармелад без сахара ассорти', 'Мармелад жевательный Черешня 300 грамм'}
    assert 'Зефир ваниль' not in names
    first = next(p for p in head['Наши похожие товары'] if p['Товар'].startswith('Мармелад без'))
    assert first['Себестоимость закупки, ₽/шт'] == '172' and 'строка 7' in first['Источник себестоимости'] and 'https' not in first['Источник себестоимости']
    assert first['Продаж в день, шт'] == '5' and first['Средняя цена продажи, ₽'] == '450'
    assert 'комиссия 18,7 %' in head['Наша структура затрат по площадкам']['WB']
    text = market.prompt(manager)
    assert 'Себестоимость' not in json.dumps(manager['Наши похожие товары'], ensure_ascii=False)
    assert 'Наша структура затрат' not in text and 'Маржа после' not in text and 'Продаж в день' in text
    assert market.finance_numbers(head) and '172' in market.finance_numbers(head)
    # A finance run is shown to a viewer without finance.read without the cost section and finance numbers.
    client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': str(uuid4())})
    job = work(client)
    with Session(client.app.state.engine) as db:
        run = db.scalar(select(IdeaResearchRun))
        assert run.finance and run.finance_numbers
        hidden = run.finance_numbers[0]
        run.report = {**run.report, 'summary': f'Наша себестоимость {hidden} ₽ — запас есть'}
        db.commit()
    client.app.state.user.update(id='pm', roles=['product_manager'])
    view = client.get(BASE + '/ideas/' + idea + '/market-research').json()['current']['report']
    assert view['economics_hidden'] and view['economics']['lines'] == [] and view['totals'] is None
    assert view['summary'].startswith('Скрыто') and view['competitors']
    with Session(client.app.state.engine) as db, pytest.raises(HTTPException) as denied:
        ai_jobs.visible(db, {'id': 'pm', 'tenant_id': 'test', 'roles': ['product_manager']}, job)
    assert denied.value.status_code == 403
    client.app.state.user.update(id='owner', roles=['head'])
    assert not client.get(BASE + '/ideas/' + idea + '/market-research').json()['current']['report']['economics_hidden']


def test_rights_caps_and_disabled_route(client, monkeypatch):
    market_seed(client); idea = create_idea(client)
    monkeypatch.setenv('IDEA_MARKET_RESEARCH_DAILY_LIMIT', '1')
    assert client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': str(uuid4())}).status_code == 202
    work(client)
    quota = client.get(BASE + '/ideas/' + idea + '/market-research').json()['quota']
    assert quota['remaining'] == 0 and not quota['available'] and 'Лимит' in quota['reason']
    denied = client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': str(uuid4())})
    assert denied.status_code == 429 and 'Лимит' in denied.json()['detail']
    monkeypatch.setenv('IDEA_MARKET_RESEARCH_DAILY_LIMIT', '5')
    monkeypatch.setattr(ai_jobs, 'daily_limit', lambda: 1)  # the organisation's daily AI cap counts too
    assert client.get(BASE + '/market-research').json()['quota']['remaining'] == 0
    monkeypatch.setattr(ai_jobs, 'daily_limit', lambda: 200)
    client.app.state.user['roles'] = ['designer']  # no access to ideas
    assert client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': str(uuid4())}).status_code == 403
    client.app.state.user['roles'] = ['head']
    with Session(client.app.state.engine) as db:
        assert market.quota(db, {'id': 'x', 'tenant_id': 'test', 'roles': ['viewer']})['can_request'] is False
    with Session(client.app.state.engine) as db:
        db.scalar(select(AIRouteConfig).where(AIRouteConfig.task_code == market.TASK)).enabled = False; db.commit()
    quota = client.get(BASE + '/market-research').json()['quota']
    assert not quota['enabled'] and 'Настройки → ИИ' in quota['reason']
    assert client.post(BASE + '/ideas/' + idea + '/market-research', json={'request_key': str(uuid4())}).status_code == 409


def test_one_research_at_a_time_long_lease_and_failure(client):
    market_seed(client); idea = create_idea(client); other = create_idea(client)
    for identity in (idea, other):
        assert client.post(BASE + '/ideas/' + identity + '/market-research', json={'request_key': str(uuid4())}).status_code == 202
    sessions = sessionmaker(bind=client.app.state.engine)
    with sessions() as db:
        first = ai_jobs.claim(db)
        assert ai_jobs.claim(db) is None  # the second research waits for the first
        job = db.get(AIJob, first)
        assert (job.lease_until - job.updated_at) >= timedelta(minutes=20)

    class Broken:
        name, region = 'local_fixture', 'local'
        async def invoke(self, request, model): raise ProviderFailure(Decimal(0), retryable=False)
    asyncio.run(ai_jobs.run(sessions, {'local_fixture': Broken()}, first))
    data = client.get(BASE + '/ideas/' + idea + '/market-research').json()
    failed = next(r for r in data['runs'] if r['status'] == 'failed')
    assert failed['error'] and data['current'] is None
    with sessions() as db:
        assert ai_jobs.claim(db)  # the next research may start now


def test_route_defaults_and_admin_timeout(client):
    from apps.api.domains.ai_gateway import RouteInput
    assert ai_jobs.ROUTE_DEFAULTS[market.TASK] == {'timeout_seconds': 600, 'retries': 1}
    assert RouteInput(version=0, task_code=market.TASK, data_class='internal', provider='codex', model='codex', region='foreign',
                      timeout_seconds=Decimal('420'), retries=1).timeout_seconds == 420


def test_migration_up_and_down(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'm.db'))
    config = Config('alembic.ini')
    with engine.connect() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, 'ff23a1b2c3d4'); conn.commit()
        conn.exec_driver_sql("INSERT INTO ideas(id,tenant_id,created_at,updated_at,title,concept,price,cost,fees_pct,min_margin_pct,components,status,reason,version) "
                             "VALUES ('i','t',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'Идея','Суть',100,20,30,20,'{}','draft','',1)")
        conn.commit()
        command.upgrade(config, 'i23a1b2c3d4e'); conn.commit()
        assert {'category', 'audience'} <= {c['name'] for c in inspect(conn).get_columns('ideas')}
        assert conn.exec_driver_sql("SELECT category, audience FROM ideas WHERE id='i'").one() == ('', '')
        assert 'idea_research_runs' in inspect(conn).get_table_names()
        assert 'ix_idea_research_runs_idea' in {i['name'] for i in inspect(conn).get_indexes('idea_research_runs')}
        command.downgrade(config, 'ff23a1b2c3d4'); conn.commit()
        assert 'idea_research_runs' not in inspect(conn).get_table_names()
        assert 'category' not in {c['name'] for c in inspect(conn).get_columns('ideas')}
        assert conn.exec_driver_sql("SELECT title FROM ideas WHERE id='i'").scalar() == 'Идея'
        command.upgrade(config, 'head'); conn.commit()


def test_regulation_codes_are_not_numbers_and_cited_pages_are_kept():
    pages = [{'url': f'https://site{i}.example/p', 'title': str(i)} for i in range(300)]
    base = report(opened_pages=pages,
                  competitors=[{'name': 'Мармелад А', 'marketplace': 'wb', 'price_rub': 489, 'source_url': 'https://site250.example/p'}],
                  risks=[{'kind': 'certification', 'text': 'Нужна декларация по ТР ТС 021/2011 и ГОСТ 6442-2014'}])
    cleaned, _, _ = market.ground(base, set())
    assert [c.name for c in cleaned.competitors] == ['Мармелад А']  # page 250 of 300 counts as returned
    assert cleaned.risks and cleaned.risks[0].text.startswith('Нужна декларация')
    urls = [p.url for p in cleaned.opened_pages]
    assert urls[0] == 'https://site250.example/p' and len(urls) == market.KEEP_PAGES
