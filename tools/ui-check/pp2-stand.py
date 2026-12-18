"""Local PP2 browser fixture on 13243 with seeded PP1 and quote history."""
import asyncio
from base64 import b64encode
from contextlib import asynccontextmanager
from datetime import timedelta
import os
from pathlib import Path
import socket
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-PP2-'):
    raise SystemExit('Expected /tmp/codex-PP2-*')
directory.mkdir(exist_ok=True)
url = f'sqlite:///{directory / "stand.sqlite"}'
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13242',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
                  MARKETPLACE_REPORTS_DATABASE_URL=url, TELEGRAM_REPORT_MENU_ENABLED='false')


def forbidden(*_args, **_kwargs):
    raise AssertionError('External connections are disabled in the PP2 stand')


socket.socket.connect = forbidden
socket.create_connection = forbidden

from fastapi import HTTPException
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from apps.api.database import migrate
from apps.api.domains.attachments import Upload
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.models import now
from apps.api.platform_models import PlatformUserPrefs
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services import platform_snapshots, supplier_idea_offers as pp2, supplier_offer_contracts as s
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from supplier_offers_fixture import DELIVERY, PACKING, seed
import uvicorn

engine = create_engine(url, connect_args={'check_same_thread': False})
sessions = sessionmaker(bind=engine)
migrate(engine)
head = {'id': 'local:pp2-head', 'tenant_id': 'pp2-visual', 'roles': ['head'], 'demo': False}

pdf = Canvas(str(directory / 'quote.pdf'))
pdf.rect(120, 640, 280, 75)
pdf.save()


def visual_quotes(db):
    target = s.SupplierQuoteTarget(units=1200, packing=PACKING, delivery_point=DELIVERY, vat='net')
    valid_until = pp2.today() + timedelta(days=45)
    for index, price in enumerate(('10.00', '11.70'), 1):
        rfq = pp2.create_rfq(db, head, s.SupplierRFQInput(
            brief_id='pp2-visual-brief', shortlist_id='pp2-visual-shortlist',
            candidate_id=f'pp2-visual-candidate-{index}', request_key=str(uuid4()),
            expected_revision=1, sample_units=12, deadline=valid_until, target=target))
        pp2.record_event(db, head, rfq.id, s.SupplierRFQEventInput(kind='outgoing', expected_version=rfq.version,
            request_key=str(uuid4()), occurred_at=now() - timedelta(days=1), party='sales@fixture.invalid', channel='Почта'))
        offer = pp2.create_offer(db, head, s.SupplierOfferInput(idea_rfq_id=rfq.id, request_key=str(uuid4())))
        pp2.record_event(db, head, rfq.id, s.SupplierRFQEventInput(kind='incoming', expected_version=rfq.version,
            request_key=str(uuid4()), occurred_at=now() - timedelta(hours=3), party='sales@fixture.invalid',
            channel='Почта', offer_id=offer.id, note='Получили условия серии'))
        text = f'Коммерческое предложение на пилотную серию\nЦена {price} EUR за упаковку\nСклад Владимир'
        pp2.attach(db, head, offer.id, Upload(object_version=offer.version, file_name='offer.txt',
            mime_type='text/plain', content_base64=b64encode(text.encode()).decode()))
        fields = {'price_unit': 'pack', 'units_per_pack': 12, 'packing': PACKING, 'delivery_point': DELIVERY,
            'lead_days': 9 + index, 'valid_until': valid_until, 'capacity_units': 4800 + index * 1200,
            'payment_terms': 'Условия оплаты: аванс 30%, остаток после приёмки', 'prepayment_pct': '30',
            'risks': 'Проверить маркировку на образце'}
        tier = {'quantity': 100, 'quantity_to': 250, 'moq': 80, 'multiple': 10, 'unit_price': price, 'currency': 'EUR'}
        basis = {key: s.SupplierQuoteManual(kind='manual') for key in fields}
        basis.update({f'tiers.0.{key}': s.SupplierQuoteManual(kind='manual') for key in tier})
        basis['tiers.0.unit_price'] = s.SupplierQuoteFragment(kind='fragment', page=1, line=2)
        pp2.edit_offer(db, head, offer.id, s.SupplierOfferEdit(expected_version=offer.version,
            terms=s.QuoteTerms(**fields, tiers=[tier], basis=basis), source='Ответ на запрос по почте'))
        pp2.confirm(db, head, offer.id, s.SupplierOfferCommand(expected_version=offer.version))
        costs = {key: {'treatment': 'not_applicable', 'basis': 'Не предусмотрено условиями поставки'}
                 for key in s.SupplierQuoteCosts.model_fields}
        costs['delivery'] = {'treatment': 'add', 'amount_rub': '6000', 'basis': 'Смета доставки на склад'}
        pp2.confirm_finance(db, head, offer.id, s.FinanceConfirm(
            expected_version=offer.version, inputs=s.FinanceInputs(currency='EUR', rate='90',
                rate_on=pp2.today(), rate_source='Ведомость финансов', price_includes_vat=True, vat_pct='20',
                tax_basis='НДС включён в цену', tax_version='Условия поставщика', costs=costs,
                replaces_ir23=['logistics'])))


with sessions.begin() as db:
    for identity, tenant, roles in (
        ('head', 'pp2-visual', ['head']),
        ('manager', 'pp2-visual', ['product_manager', 'marketplace_manager']),
        ('buyer', 'pp2-flow', ['buyer']),
        ('finance', 'pp2-flow', ['finance']),
    ):
        login = f'pp2-{identity}'
        db.add(LocalAccount(id=login, tenant_id=tenant, login=login, roles=roles,
                            password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
        db.add(Employee(tenant_id=tenant, subject=f'local:{login}', name=login, roles=roles))
        db.add(PlatformUserPrefs(tenant_id=tenant, subject=f'local:{login}', prefs={'panel_width': 560, 'theme': 'dark'}))
    seed(db, 'pp2-visual', 'pp2-visual')
    seed(db, 'pp2-flow', 'pp2-flow')
    visual_quotes(db)


class FinishReadProjections:
    """Make snapshot-backed fixture reads available without a production worker."""

    def __init__(self, application):
        self.app = application
        self.lock = asyncio.Lock()

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('method') != 'GET' or scope.get('path') == '/v3/events':
            await self.app(scope, receive, send)
            return
        messages = []

        async def capture(message):
            messages.append(message)

        await self.app(scope, receive, capture)
        if messages and messages[0].get('status') == 503 and (b'retry-after', b'2') in messages[0].get('headers', []):
            async with self.lock:
                with Session(engine) as db:
                    query = select(PlatformReadSnapshot).where(PlatformReadSnapshot.requested_at.is_not(None))
                    keys = [(row.tenant_id, row.kind, row.key) for row in db.scalars(query)]
                for key in keys:
                    try:
                        await asyncio.to_thread(platform_snapshots.refresh, engine, key)
                    except HTTPException as error:
                        if error.status_code != 503:
                            raise
            messages.clear()
            sent = False

            async def replay():
                nonlocal sent
                if sent:
                    await asyncio.Future()
                sent = True
                return {'type': 'http.request', 'body': b'', 'more_body': False}

            await self.app(dict(scope), replay, capture)
        for message in messages:
            await send(message)


app.add_middleware(FinishReadProjections)


@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()
    try:
        yield
    finally:
        engine.dispose()


app.router.lifespan_context = lifespan
uvicorn.run(app, host='127.0.0.1', port=13243, log_level='warning', access_log=False)
