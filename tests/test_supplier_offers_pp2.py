"""PP2 HTTP operations, ACLs, offline AI, financial normalization and installation."""
import asyncio
from base64 import b64encode
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session, sessionmaker

from apps.api.ai_job_models import AIJob
from apps.api.ai_models import AIRouteConfig
from apps.api.committee_models import CommitteeCase, CommitteeSnapshot
from apps.api.domains import ai_jobs as jobs_api, attachments
from apps.api.domains.platform_v3 import jobs, supplier_offers as routes
from apps.api.models import Audit, now
from apps.api.services import ai_jobs, supplier_offer_ai as ai, supplier_offer_comparison as compare
from apps.api.services import supplier_offer_contracts as s
from apps.api.services import supplier_quote_document
from apps.api.services.ai_gateway import ProviderResult
from apps.api.supplier_offer_models import SupplierIdeaRFQ
from apps.api.workspace_models import Employee, Idea

from supplier_offers_fixture import DELIVERY, PACKING, seed
from test_platform_ops import client as ops_client, offline  # noqa: F401

ROOT = '/v3/supplier-research'
BRIEF = 'pp2-brief'
RFQS = ROOT + '/idea-rfqs'
OFFERS = ROOT + '/offers'
COMPARE = ROOT + '/comparisons/' + BRIEF
ACTORS = {'buyer': ['buyer'], 'finance': ['finance'], 'manager': ['product_manager', 'marketplace_manager'],
          'outside': ['marketplace_manager'], 'head': ['head'], 'analyst': ['analyst']}
MANUAL = {'kind': 'manual'}
FUTURE = (date.today() + timedelta(days=45)).isoformat()


@pytest.fixture
def client(ops_client):
    ops_client.app.include_router(routes.router, prefix='/v3')
    ops_client.app.include_router(attachments.router)
    ops_client.app.include_router(jobs.router, prefix='/v3')
    ops_client.app.include_router(jobs_api.router)
    with Session(ops_client.app.state.engine) as db:
        seed(db, 'test', 'pp2')
        seed(db, 'other', 'foreign')
        for identity, roles in ACTORS.items():
            db.add(Employee(tenant_id='test', subject=identity, name=identity, roles=roles))
        db.commit()
    as_role(ops_client, 'buyer')
    return ops_client


def as_role(client, role, tenant='test'):
    client.app.state.user = {'id': role, 'roles': ACTORS[role], 'tenant_id': tenant, 'demo': False}


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def request_payload(candidate=1, **extra):
    return {'brief_id': BRIEF, 'candidate_id': f'pp2-candidate-{candidate}', 'shortlist_id': 'pp2-shortlist',
            'expected_revision': 1, 'sample_units': 12, 'deadline': FUTURE, 'request_key': str(uuid4()),
            'target': {'units': 1200, 'packing': PACKING, 'delivery_point': DELIVERY, 'vat': 'net'}, **extra}


def make_rfq(client, **extra):
    return ok(client.post(RFQS, json=request_payload(**extra)), 201)


def make_offer(client, rfq):
    body = {'idea_rfq_id': rfq['id'], 'request_key': str(uuid4())}
    item = ok(client.post(OFFERS, json=body), 201)
    assert ok(client.post(OFFERS, json=body), 201)['id'] == item['id']
    return item


def terms(*, currency='EUR', **changes):
    values = {
        'price_unit': 'pack', 'units_per_pack': 12, 'packing': PACKING, 'delivery_point': DELIVERY,
        'lead_days': 10, 'valid_until': FUTURE, 'payment_terms': 'Условия оплаты: 30% предоплата',
        'prepayment_pct': '30', 'risks': 'Закрытые условия цены 10 EUR',
        'tiers': [{'quantity': 100, 'quantity_to': 200, 'moq': 80, 'multiple': 10, 'unit_price': '10.00', 'currency': currency}],
        **changes,
    }
    basis = {key: MANUAL for key, value in values.items() if key != 'tiers' and value is not None}
    for i, tier in enumerate(values['tiers']):
        basis.update({f'tiers.{i}.{key}': MANUAL for key, value in tier.items() if value is not None})
    return {**values, 'basis': basis}


def finance_inputs():
    costs = {key: {'treatment': 'add', 'amount_rub': value, 'basis': 'Согласованный расчёт партии'}
             for key, value in {'delivery': '3000', 'duties': '1200', 'certification': '600', 'one_off': '1200'}.items()}
    costs['taxes'] = {'treatment': 'included', 'basis': 'Возмещаемый НДС товара выделен из цены'}
    return {'currency': 'EUR', 'rate': '90.000000', 'rate_on': date.today().isoformat(), 'rate_source': 'Внутренняя справка',
            'price_includes_vat': True, 'vat_pct': '20', 'tax_basis': 'НДС выделен по документу', 'tax_version': 'Условия КП',
            'replaces_ir23': ['logistics'], 'costs': costs}


def edit(client, offer, data, **kwargs):
    return client.patch(f'{OFFERS}/{offer["id"]}', json={
        'expected_version': offer['version'], 'terms': data, **kwargs,
    })


def action(client, offer, action_name, **kwargs):
    return client.post(f'{OFFERS}/{offer["id"]}/{action_name}', json={'expected_version': offer['version'], **kwargs})


def test_manual_rfqs_and_economics(client):
    initial = ok(client.get(RFQS, params={'brief_id': BRIEF}))
    assert initial['items'] == [] and len(initial['candidates']) == 2 and not initial['ai_extract'] and not initial['ai_draft']
    assert all(x['status'] == 'missing' for x in ok(client.get(COMPARE))['candidates'])
    body = request_payload()
    assert client.post(RFQS, json={**body, 'candidate_id': 'foreign-candidate-1'}).status_code == 422
    rfq = ok(client.post(RFQS, json=body), 201)
    assert ok(client.post(RFQS, json=body), 201) == rfq
    assert ok(client.post(RFQS, json=request_payload()), 201)['id'] == rfq['id']
    assert client.post(RFQS, json={**body, 'candidate_id': 'pp2-candidate-2'}).status_code == 409
    assert all(value in rfq['letter'] for value in (PACKING, DELIVERY, '1200', '12 шт.', 'Декларация соответствия'))
    assert '149 999' not in rfq['letter']
    assert client.get(f'{RFQS}/{rfq["id"]}').headers['cache-control'] == 'no-store'
    prefix = f'{RFQS}/{rfq["id"]}'
    code = {'expected_version': rfq['version'], 'request_key': str(uuid4())}
    assert ok(client.post(prefix + '/draft', json=code), 202) == {'enabled': False, 'job_id': None}
    with Session(client.app.state.engine) as db:
        assert not db.scalars(select(AIJob).where(AIJob.task_code.in_(ai.TASKS))).all()
    event = {**code, 'kind': 'outgoing', 'occurred_at': now().isoformat(), 'party': 'quotes@example.invalid',
             'channel': 'Почта', 'letter_hash': rfq['letter_hash']}
    sent = ok(client.post(prefix + '/events', json=event))
    assert ok(client.post(prefix + '/events', json=event)) == sent
    assert sent['status'] == 'sent' and sent['events'][0]['letter_hash'] == rfq['letter_hash']
    assert client.post(prefix + '/events', json={**event, 'party': 'other@example.invalid'}).status_code == 409
    assert client.post(prefix + '/events', json={**event, 'request_key': str(uuid4())}).status_code == 409

    offer = make_offer(client, rfq)
    assert ok(client.get(OFFERS, params={'idea_rfq_id': rfq['id']}))[0]['status'] == 'draft'
    assert ok(action(client, offer, 'extract', request_key=str(uuid4())), 202)['enabled'] is False
    incoming = {**event, 'expected_version': sent['version'], 'request_key': str(uuid4()), 'kind': 'incoming',
                'letter_hash': None, 'occurred_at': now().isoformat(), 'offer_id': offer['id']}
    answered = ok(client.post(prefix + '/events', json=incoming))
    assert answered['status'] == 'answered' and answered['events'][1]['offer_id'] == offer['id']
    bad = terms()
    bad['basis'].pop('tiers.0.currency')
    assert edit(client, offer, bad).status_code == 422
    assert edit(client, offer, terms(tiers=[{'quantity': 1.5}])).status_code == 422
    assert edit(client, offer, terms(currency='ABC')).status_code == 422
    edited = ok(edit(client, offer, terms(), source='Ответ поставщика'))
    assert edited['terms']['tiers'][0]['unit_price'] == '10.00'
    assert edited['terms']['basis']['tiers.0.unit_price'] == MANUAL
    assert edit(client, offer, terms()).status_code == 409
    assert action(client, edited, 'finance', inputs=finance_inputs()).status_code == 403
    confirmed = ok(action(client, edited, 'confirm'))
    assert confirmed['confirmed_by'] == 'buyer'
    assert edit(client, confirmed, terms()).status_code == 422
    assert ok(client.get(COMPARE))['candidates'][0]['economics'] is None

    as_role(client, 'finance')
    assert ok(client.get(f'{OFFERS}/{offer["id"]}'))['terms']['tiers'][0]['currency'] == 'EUR'
    no_fx = ok(client.get(COMPARE))['candidates'][0]
    assert no_fx['economics']['tco_unit'] is None and 'Финансы' in no_fx['economics']['reasons'][0]
    assert edit(client, offer, terms()).status_code == 403
    assert client.post(prefix + '/events', json=event).status_code == 403
    assert action(client, confirmed, 'finance', inputs={**finance_inputs(), 'currency': 'USD'}).status_code == 422
    checked = ok(action(client, confirmed, 'finance', inputs=finance_inputs()))
    assert checked['finance_by'] == 'finance'
    math = ok(client.get(COMPARE))['candidates'][0]['economics']
    assert (math['order_units'], math['tco_batch'], math['tco_unit'], math['ir23_unit'], math['delta_unit']) == (100, '81000.00', '67.50', '118.00', '-50.50')
    assert (math['margin_pct'], math['min_margin_pct'], math['margin_gap_pp']) == ('48.50', '30.00', '18.50')

    as_role(client, 'manager')
    assert client.get(prefix).status_code == 403
    assert client.get(f'{OFFERS}/{offer["id"]}').status_code == 403
    projected = ok(client.get(COMPARE))
    assert not projected['finance_visible'] and projected['market_research_ref'] is None
    public_row = projected['candidates'][0]
    assert public_row['economics'] is None and public_row['payment_terms'] is None and public_row['risks'] is None
    as_role(client, 'outside')
    assert client.get(COMPARE).status_code == 403
    as_role(client, 'buyer', tenant='other')
    assert client.get(COMPARE).status_code == 404
    assert client.get(prefix).status_code == 404
    assert client.get(f'{OFFERS}/{offer["id"]}').status_code == 404
    as_role(client, 'buyer')
    with Session(client.app.state.engine) as db:
        kinds = {row.action for row in db.scalars(select(Audit))}
        assert {'supplier_rfq.created', 'supplier_rfq.outgoing', 'supplier_rfq.incoming',
                'supplier_offer.created', 'supplier_offer.edited', 'supplier_offer.confirmed',
                'supplier_offer.finance_confirmed'} <= kinds


def pdf(*, scanned=False):
    buffer = BytesIO()
    c = Canvas(buffer)
    for index in range(2):
        if scanned:
            c.rect(100, 100, 200, 200, fill=True)
        else:
            c.drawString(50, 700, f'Page {index + 1} quote EUR 10.00')
        c.showPage()
    c.save()
    return buffer.getvalue()


def attach(client, offer, data, name='quote.pdf', mime='application/pdf'):
    return client.post(f'{OFFERS}/{offer["id"]}/attachments', json={
        'object_version': offer['version'], 'file_name': name, 'mime_type': mime,
        'content_base64': b64encode(data).decode(),
    })


def test_attachments_local_extraction_and_revision_history(client):
    rfq = make_rfq(client)
    first = make_offer(client, rfq)
    assert attach(client, first, b'bad', 'quote.pdf', 'text/plain').status_code == 422
    assert attach(client, first, b'not PDF').status_code == 422
    assert attach(client, first, b'a' * (5 * 1024 * 1024 + 1), 'q.txt', 'text/plain').status_code in (413, 422)
    content = '\nЦена 10 EUR\n\nМОК 100'.encode()
    uploaded = ok(attach(client, first, content, 'quote.txt', 'text/plain'), 201)
    assert uploaded['document']['status'] == 'text'
    assert [(x['page'], x['line']) for x in uploaded['document']['lines']] == [(1, 2), (1, 4)]
    assert ok(attach(client, first, content, 'quote.txt', 'text/plain'), 201) == uploaded
    assert attach(client, uploaded, b'Another quote', 'quote.txt', 'text/plain').status_code == 422
    path = f'{OFFERS}/{first["id"]}/attachments/download'
    downloaded = client.get(path)
    assert downloaded.content == content and downloaded.headers['cache-control'] == 'no-store'
    legacy_download = f'/attachments/{uploaded["document"]["attachment_id"]}/download'
    assert client.get(legacy_download).content == content
    as_role(client, 'manager')
    for url in (path, legacy_download):
        assert client.get(url).status_code == 403
    as_role(client, 'buyer', tenant='other')
    assert client.get(legacy_download).status_code == 404
    as_role(client, 'buyer')
    data = terms()
    key = 'tiers.0.unit_price'
    data['basis'][key] = {'kind': 'fragment', 'page': 3, 'line': 1}
    assert edit(client, uploaded, data).status_code == 422
    data['basis'][key]['page'] = 1
    data['basis'][key]['line'] = 2
    edited = ok(edit(client, uploaded, data))
    assert edited['terms']['basis'][key] == {'kind': 'fragment', 'page': 1, 'line': 2}
    ok(action(client, edited, 'confirm'))

    second = make_offer(client, rfq)
    assert second['revision'] == 2
    as_role(client, 'head')
    assert ok(client.get(COMPARE))['candidates'][0]['offer_revision'] == 1
    as_role(client, 'buyer')
    ok(action(client, ok(edit(client, second, terms())), 'confirm'))
    items = ok(client.get(OFFERS, params={'idea_rfq_id': rfq['id']}))
    assert [item['status'] for item in items] == ['confirmed', 'superseded']
    assert client.get(path).content == content


def test_pdf_without_parser_saves_original_and_allows_manual_entry(client, monkeypatch):
    monkeypatch.setattr(supplier_quote_document, 'find_spec', lambda _: None)
    offer = make_offer(client, make_rfq(client))
    content = pdf()
    uploaded = ok(attach(client, offer, content), 201)
    document = uploaded['document']
    assert document['status'] == 'unavailable' and document['lines'] == []
    assert document['reason'] == 'Текст из PDF не извлечён: на сервере нет модуля разбора PDF. Введите КП вручную'
    assert client.get(f'{OFFERS}/{offer["id"]}/attachments/download').content == content
    confirmed = ok(action(client, ok(edit(client, uploaded, terms())), 'confirm'))
    assert confirmed['terms']['basis']['tiers.0.unit_price'] == MANUAL


@pytest.mark.parametrize('scanned', [False, True])
def test_pdf_extraction(client, scanned):
    pytest.importorskip('pypdfium2')
    offer = make_offer(client, make_rfq(client))
    document = ok(attach(client, offer, pdf(scanned=scanned)), 201)['document']
    if scanned:
        assert document['status'] == 'empty' and document['lines'] == []
    else:
        assert document['status'] == 'text'
        assert [(x['page'], x['line']) for x in document['lines']] == [(1, 1), (2, 1)]


@pytest.mark.parametrize(('source', 'goal', 'gap'), [
    ('rfq', '30.00', '18.50'), ('committee', '25.00', '23.50'), ('missing', None, None),
])
def test_historical_brief_uses_matching_idea_version(client, source, goal, gap):
    rfq = make_rfq(client)
    offer = make_offer(client, rfq)
    confirmed = ok(action(client, ok(edit(client, offer, terms())), 'confirm'))
    as_role(client, 'finance')
    ok(action(client, confirmed, 'finance', inputs=finance_inputs()))

    with Session(client.app.state.engine) as db:
        idea = db.get(Idea, 'pp2-idea')
        idea.version = 2
        idea.min_margin_pct = Decimal('60.00')
        if source != 'rfq':
            db.get(SupplierIdeaRFQ, rfq['id']).idea_min_margin_pct = None
        case = CommitteeCase(id='pp2-case', tenant_id='test', idea_id=idea.id, idea_version=2, owner_id='manager')
        db.add(case)
        db.flush()
        for version, margin in ((1, '25.00' if source == 'committee' else None), (2, '60.00')):
            db.add(CommitteeSnapshot(tenant_id='test', case_id=case.id, idea_version=version,
                                     research_ref='pp2-ir23', content_hash='a' * 64,
                                     content={'idea_economics': {'min_margin_pct': margin}}))
        db.commit()

    actual = ok(client.get(COMPARE))['candidates'][0]['economics']
    assert (actual['margin_pct'], actual['min_margin_pct'], actual['margin_gap_pp']) == ('48.50', goal, gap)
    if source == 'missing':
        assert 'целевая маржа не сохранена' in actual['margin_goal_reason']
    else:
        assert actual['margin_goal_reason'] is None


@pytest.mark.parametrize(('changes', 'message'), [
    ({'units_per_pack': 13}, 'делится'),
    ({'packing': 'Коробка 150 г'}, 'Фасовка'),
    ({'delivery_point': 'Другой склад'}, 'Точка поставки'),
    ({'valid_until': '2020-01-01'}, 'просрочено'),
    ({'tiers': [{'quantity': 1, 'quantity_to': 99, 'moq': 1, 'multiple': 1, 'currency': 'EUR', 'unit_price': '10'}]}, 'вне'),
    ({'tiers': [{'quantity': 1, 'open_ended': True, 'moq': 101, 'multiple': 1, 'currency': 'EUR', 'unit_price': '10'}]}, 'МОК'),
    ({'tiers': [{'quantity': 1, 'open_ended': True, 'moq': 1, 'multiple': 9, 'currency': 'EUR', 'unit_price': '10'}]}, 'кратность'),
])
def test_comparison_reasons(changes, message):
    target = s.SupplierQuoteTarget.model_validate(request_payload()['target'])
    calculation = compare.normalize(target, s.QuoteTerms.model_validate(terms(**changes)),
                                    s.FinanceInputs.model_validate(finance_inputs()), today=date.today())
    assert calculation.tco_unit is None and any(message in reason for reason in calculation.reasons)


def test_piece_vs_pack_and_gross_finance():
    target = s.SupplierQuoteTarget.model_validate({**request_payload()['target'], 'vat': 'gross'})
    data = terms(price_unit='piece', units_per_pack=None, tiers=[
        {'quantity': 200, 'open_ended': True, 'moq': 100, 'multiple': 100, 'currency': 'USD', 'unit_price': '2'}])
    inputs = s.FinanceInputs.model_validate({**finance_inputs(), 'currency': 'USD', 'rate': '75', 'price_includes_vat': False})
    actual = compare.normalize(target, s.QuoteTerms.model_validate(data), inputs, today=date.today())
    assert actual.order_units == 1200 and actual.tco_unit == Decimal('185.00')


def test_enabled_ai_uses_stub_and_grounds_fields(client):
    rfq = make_rfq(client)
    offer = make_offer(client, rfq)
    uploaded = ok(attach(client, offer, 'Цена 10,00 EUR за штуку'.encode(), 'qu.txt', 'text/plain'), 201)
    sessions = sessionmaker(bind=client.app.state.engine)
    with sessions.begin() as db:
        for task in ai.TASKS:
            db.add(AIRouteConfig(tenant_id='test', task_code=task, data_class='internal',
                                 provider='fixture', model='fixture', region='foreign', enabled=True, retries=0))
    ready = ok(client.get(RFQS, params={'brief_id': BRIEF}))
    assert not ready['ai_extract'] and not ready['ai_draft']
    with sessions.begin() as db:
        for config in db.scalars(select(AIRouteConfig)):
            config.region = 'local'

    class Local:
        name = 'fixture'
        region = 'local'

        async def invoke(self, request, _model):
            ref = {'kind': 'fragment', 'page': 1, 'line': 1}
            if request.task_code == ai.LETTER:
                payload = {'subject': rfq['subject'], 'body': rfq['letter'], 'requirements': sorted(ai.REQUIREMENTS)}
            else:
                assert 'Цена 10,00 EUR' in request.input_text
                payload = {'terms': {'tiers': [{'unit_price': '10.00', 'currency': 'EUR'}],
                                     'basis': {'tiers.0.unit_price': ref, 'tiers.0.currency': ref}}}
            return ProviderResult(payload=payload, cost=Decimal(0), tokens=5)

    draft = ok(client.post(f'{RFQS}/{rfq["id"]}/draft', json={
        'expected_version': rfq['version'], 'request_key': str(uuid4()),
    }), 202)
    extraction = ok(action(client, uploaded, 'extract', request_key=str(uuid4())), 202)
    queue = ok(client.get('/v3/jobs'))
    assert {item['result_title'] for item in queue['items']} >= {'Черновик письма поставщику', 'Разбор коммерческого предложения'}
    for expected in (draft, extraction):
        with sessions() as db:
            identity = ai_jobs.claim(db)
            assert identity == expected['job_id']
        asyncio.run(ai_jobs.run(sessions, {'fixture': Local()}, identity))
        result = ok(client.get(ROOT + f'/offer-ai-jobs/{identity}'))
        assert result['status'] == 'done', result
    assert result['quote']['terms']['tiers'][0]['unit_price'] == '10.00'
    assert ok(client.get(f'{OFFERS}/{offer["id"]}'))['terms']['tiers'] == []
    assert client.post('/v2/ai/jobs', json={'task_code': ai.QUOTE, 'subject_id': uploaded['id'],
                                        'idempotency_key': str(uuid4())}).status_code == 422
    with pytest.raises(ValueError):
        ai.quote_check({'document': {'lines': [{'page': 1, 'line': 1, 'text': 'Цена −10 EUR'}]}},
            s.QuoteDraft(terms=s.QuoteTerms.model_validate(result['quote']['terms'])))


def test_migration_round_trip(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "pp2.sqlite"}')
    config = Config('alembic.ini')
    tables = {'supplier_idea_rfqs', 'supplier_idea_rfq_events', 'supplier_offer_versions'}
    with engine.connect() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, 'ak3a1b2c3d4e')
        conn.commit()
        previous = set(inspect(conn).get_table_names())
        command.upgrade(config, 'pp2a1b2c3d4e')
        conn.commit()
        assert set(inspect(conn).get_table_names()) - previous == tables
        assert len(inspect(conn).get_foreign_keys('supplier_offer_versions')) == 5
        command.upgrade(config, 'head')
        conn.commit()
        command.check(config)
        command.downgrade(config, 'pp2a1b2c3d4e')
        conn.commit()
        command.downgrade(config, 'ak3a1b2c3d4e')
        conn.commit()
        assert set(inspect(conn).get_table_names()) == previous
        command.upgrade(config, 'head')
        conn.commit()
        assert tables <= set(inspect(conn).get_table_names())
    engine.dispose()
