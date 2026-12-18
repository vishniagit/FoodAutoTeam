"""Local PP3 fixture. Run with a private directory in /tmp and the repository venv."""
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
import json
import os
from pathlib import Path
import socket
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-PP3-'):
    raise SystemExit('Expected /tmp/codex-PP3-*')
directory.mkdir(exist_ok=True)
host = os.getenv('PP3_LOOPBACK', '127.0.0.1')
if host not in ('127.0.0.1', '127.0.0.2'):
    raise SystemExit('PP3 stand requires loopback')
url = f'sqlite:///{directory / "stand.sqlite"}'
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN=f'http://{host}:13242',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
                  MARKETPLACE_REPORTS_DATABASE_URL=url, TELEGRAM_REPORT_MENU_ENABLED='false')


def forbidden(*_args, **_kwargs):
    raise AssertionError('External connections are disabled on the PP3 stand')


socket.socket.connect = forbidden
socket.create_connection = forbidden

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
import uvicorn

from apps.api.committee_models import CommitteeCondition, CommitteeDecision, CommitteeItem, CommitteeMember
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.models import SKU, now
from apps.api.platform_models import PlatformUserPrefs
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services import platform_snapshots, supplier_idea_offers, supplier_research_samples, supplier_selection
from apps.api.services import supplier_selection_contracts as s
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.sku_launch_models import SKULaunchRequest
from apps.api.workspace_models import Employee
from supplier_selection_fixture import managed_plan, seed_selection

engine = create_engine(url, connect_args={'check_same_thread': False})
migrate(engine)
head = {'id': 'local:pp3-head', 'tenant_id': 'pp3', 'roles': ['head'], 'demo': False}


def draft_sku(db, idea):
    sku = SKU(tenant_id=idea.tenant_id, code=idea.id.removesuffix('-idea').upper(), name=idea.title,
              category=idea.category, stock=0, price=300, cost=110, status='draft', channels=[])
    db.add(sku)
    db.flush()
    db.add(SKULaunchRequest(id=str(uuid4()), tenant_id=idea.tenant_id, idea_id=idea.id, idea_version=idea.version,
        internal_code=sku.code, actor=head['id'], idempotency_key=str(uuid4()), source_hash='a'*64, request_hash='b'*64,
        grounds={}, product={}, status='draft_created', sku_id=sku.id))
    db.flush()


def condition(db, plan):
    db.add(CommitteeCondition(tenant_id=head['tenant_id'], decision_id=plan.decision_id,
        requirement={'description': 'Для первой закупки нужен принятый образец', 'stage': 'before_purchase',
                     'assignee_id': 'pp3-head', 'verifier_id': 'pp3-manager',
                     'due_on': str(supplier_idea_offers.today() + timedelta(days=45)),
                     'supplier_rule': {'kind': 'sample_accepted'}}))
    decision = db.get(CommitteeDecision, plan.decision_id)
    item = db.get(CommitteeItem, decision.item_id)
    db.add(CommitteeMember(tenant_id=head['tenant_id'], meeting_id=item.meeting_id, seat_id='manager',
        employee_id='pp3-manager', subject='local:pp3-manager', name='Анна, продакт',
        roles=['product_manager', 'marketplace_manager'], voting=False, chair=False, substitute=False))
    db.flush()


def key():
    return str(uuid4())


def prepare_sample(db, offer, *, accepted):
    sample = supplier_research_samples.create(db, head, s.SampleRequest(offer_id=offer.id, expected_version=offer.version,
        request_key=key(), quantity=10, amount='800', due_on=supplier_idea_offers.today() + timedelta(days=8)))
    def action(current, name, **fields):
        return supplier_research_samples.command(db, head, current.id,
            s.SampleCommand(action=name, request_key=key(), expected_version=current.version, **fields))
    sample = action(sample, 'assign', quality_id='pp3-head', tasters=['pp3-head'])
    sample = action(sample, 'shipped', tracking='СДЭК 1029384756')
    sample = action(sample, 'received', lot='Осень 26 / 18')
    if accepted:
        sample = action(sample, 'evaluate', scores=[s.SampleScore(criterion=criterion, score=5, comment='Сверено с ТЗ')
            for criterion in supplier_research_samples.CHECKLIST])
        sample = action(sample, 'accepted', reason='Маркировка и характеристики соответствуют ТЗ')
    return sample


routes = {}
with Session(engine) as db, db.begin():
    for suffix, name, roles in (
        ('head', 'Ольга, руководитель', ['head']),
        ('manager', 'Анна, продакт', ['product_manager', 'marketplace_manager']),
        ('logistician', 'Сергей, проверка качества', ['logistician']),
    ):
        login = 'pp3-' + suffix
        db.add(LocalAccount(id=login, tenant_id=head['tenant_id'], login=login, roles=roles,
                            password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
        db.add(Employee(id=login, tenant_id=head['tenant_id'], subject=f'local:{login}', name=name, roles=roles))
        db.add(PlatformUserPrefs(tenant_id=head['tenant_id'], subject=f'local:{login}',
                                 prefs={'panel_width': 580, 'theme': 'dark', 'reduced_motion': True}))
    db.flush()
    for mode in ('visual', 'flow'):
        idea, offers = seed_selection(db, head, 'pp3-' + mode)
        plan = managed_plan(db, head, idea, 'local:pp3-manager', limits={})
        plan.estimate = {'limits': {key: '18000' for key in supplier_selection.launch.ARTICLES}, 'basis': 'Смета пилотной партии'}
        plan.estimate_version, plan.confirmed_by = 1, head['id']
        plan.confirmed_at = now()
        condition(db, plan)
        draft_sku(db, idea)
        routes[mode] = {'idea': f'/new-products?kind=idea&selected={idea.id}',
                        'launch': f'/new-products?tab=committee&launch={plan.id}'}
        if mode == 'visual':
            sample = prepare_sample(db, offers[0], accepted=True)
            body = s.SelectionInput(idea_id=idea.id, offer_id=offers[0].id, expected_version=idea.version, sample_id=sample.id)
            preview, _, _ = supplier_selection.preview(db, head, body)
            if not preview.can_apply:
                raise AssertionError(preview)
            row = supplier_selection.apply(db, head, s.SelectionCommit(**body.model_dump(),
                request_key=key(), fingerprint=preview.fingerprint))
            routes[mode].update(sample=f'/new-products?tab=samples&researchSample={sample.id}',
                                purchase=f'/supply?tab=orders&pp3Selection={row.id}')
(directory / 'routes.json').write_text(json.dumps(routes), encoding='utf-8')


class FinishReadProjections:
    """Materialize snapshot-backed pages in the fixture API process."""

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
                    rows = db.scalars(select(PlatformReadSnapshot).where(PlatformReadSnapshot.requested_at.is_not(None)))
                    keys = [(row.tenant_id, row.kind, row.key) for row in rows]
                for key in keys:
                    try:
                        await asyncio.to_thread(platform_snapshots.refresh, engine, key)
                    except HTTPException as error:
                        if error.status_code != 503:
                            raise
            sent = False

            async def replay():
                nonlocal sent
                if sent:
                    await asyncio.Future()
                sent = True
                return {'type': 'http.request', 'body': b'', 'more_body': False}

            await self.app(dict(scope), replay, send)
        else:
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
uvicorn.run(app, host=host, port=13243, log_level='warning', access_log=False)
