"""T24 isolated SQLite + mocked AI (copy of the U22 stand on ports 13220/13221): realistic reviews and unassigned
expenses for the template gallery; table_ai_cell answers come from apps.api.services.ai_table_mock through the real checks.
T24_AI_DELAY=seconds slows the mock AI
so progress states can be captured; Ozon/ЯМ ad charges are added to the synthetic facts.
Adds long-named products, marketplace sales facts for 150 days and a synthetic weekly-signals read model.
External sockets, HTTP and Codex are forbidden."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--directory', type=Path, required=True)
args = parser.parse_args()
directory = args.directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('claude-t24-'):
    raise SystemExit('Expected /tmp/claude-t24-*')
directory.mkdir(exist_ok=True)
database = directory/'stand.sqlite'
os.environ.update(DATABASE_URL='sqlite:///'+str(database), PLATFORM_MODE='true', AUTO_MIGRATE='false',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false',
    DEMO_MODE='false', DEMO_ENABLED='false', AUTH_DEMO_ENABLED='false', LOCAL_AUTH_ENABLED='true',
    COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13220', MARKETPLACE_TENANT_ID='pa1', AI_PROVIDER='none',
    MARKETPLACE_REPORTS_DB=str(directory/'legacy.sqlite'), WB_ACCOUNT_ID='one', OZON_ACCOUNT_ID='one', YANDEX_BUSINESS_ID='one')
for _key in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN', 'MARKETPLACE_REPORTS_DATABASE_URL'): os.environ.pop(_key, None)
import httpx
from fastapi import HTTPException


def forbidden(*args, **kwargs):
    raise RuntimeError('External I/O is forbidden in the H18 fixture')


async def async_forbidden(*args, **kwargs):
    forbidden()


socket.socket.connect = forbidden
socket.create_connection = forbidden
httpx.Client.send = forbidden
httpx.AsyncClient.send = async_forbidden
subprocess.Popen = forbidden
asyncio.create_subprocess_exec = async_forbidden
asyncio.create_subprocess_shell = async_forbidden
from apps.api.connectors import codex_cli
codex_cli.complete = async_forbidden
from apps.api.main import app
from apps.api.database import migrate
from apps.api.models import Task, now
from apps.api.workspace_models import Employee, Review
from apps.api.local_account_models import LocalAccount
from apps.api.opex_models import OpexEntry, CashPayrollGrant
from apps.api.ai_models import AIRouteConfig, AIBudget
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.report_models import FactSKUDay, FACT_METRICS, BITS
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services import platform_snapshots, ai_jobs, price_advice
from apps.api.services.ai_gateway import ProviderResult, user_key
from apps.api.services.marketplace_reports import today
from sqlalchemy import create_engine, select, inspect
from sqlalchemy.orm import Session, sessionmaker
from test_platform_api_core import populated


# H18: long product names, three marketplaces, 150 days of sales/returns so that the
# report has a comparison period and the decision table has long reasons.
H18_PRODUCTS = [
    ('s01', 'Зефир без сахара в шоколаде низкокалорийный Сладкая Фисташка', 'Зефир', 349, 14),
    ('s02', 'Зефир без сахара в шоколаде низкокалорийный Сливочный крем (Пломбир)', 'Зефир', 349, 12),
    ('s03', 'ПП Сгущенка без сахара низкокалорийная 2 штуки', 'Сгущенка', 459, 22),
    ('s04', 'Зефир без сахара в шоколаде низкокалорийный Лимонный пирог', 'Зефир', 349, 6),
    ('s05', 'ПП Вареная Сгущенка без сахара низкокалорийная 2 шт', 'Сгущенка', 469, 15),
    ('s06', 'Мягкий грильяж ручной работы 2 упаковки', 'Конфеты', 399, 3),
    ('s07', 'Зефир без сахара в шоколаде низкокалорийный Тоффи', 'Зефир', 349, 4),
    ('s08', 'Кедровый белок (протеин) микс растворимый 250 грамм', 'Протеин', 1290, 9),
    ('s09', 'ПП пастила фруктово-ягодная 800 грамм без сахара и консервантов', 'Пастила', 590, 7),
    ('s10', 'Куриный бульон костный питьевой в саше, 10 порций по 25 грамм', 'Бульоны', 690, 5),
    ('s11', 'Ассорти полезного зефира без сахара в шоколаде 6 вкусов, подарочный набор', 'Зефир', 899, 11),
    ('s12', 'ПП батончики Апельсиновое печенье без сахара 12 штук', 'Батончики', 1099, 4),
]


def seed_h18(db):
    from apps.api.models import SKU
    from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceJob as Job, MarketplaceFact as Fact
    end = today()-timedelta(days=1)
    start = end-timedelta(days=150)
    for n, (sku, name, category, price, daily) in enumerate(H18_PRODUCTS):
        db.add(SKU(id=sku, tenant_id='pa1', code='ST-'+sku.upper(), name=name, category=category, brand='SlimTeam',
            stock=40+n*7, price=price, cost=round(price*.38), status='active'))
    for p, provider in enumerate(('wb', 'ozon', 'ym')):
        job = Job(tenant_id='pa1', account_id=provider, stream_id=provider+'-sales', kind='sales', status='done',
            since=start, until=end, next_attempt_at=now(), result={'available_reports': 1})
        db.add(job); db.flush()
        for n, (sku, name, category, price, daily) in enumerate(H18_PRODUCTS):
            if provider == 'ym' and n % 3: continue
            external = str((551715098 if provider == 'wb' else 1206010216 if provider == 'ozon' else 88001234)+n*3412117)
            title = name if provider != 'ozon' else name+' — SlimTeam'
            db.add(Offer(id=f'h18-{provider}-{sku}', tenant_id='pa1', account_id=provider, external_sku=external,
                article=f'1201010{210+n}', name=title, sku_id=sku, unit_factor=1, confirmed_by='person'))
            db.add(Fact(tenant_id='pa1', account_id=provider, kind='stocks', source_id=f'h18:{external}:stock', external_sku=external,
                day=end, category='quantity', amount=0, quantity=(n*13) % 70, raw={}, payload_hash='0'*64, job_id=job.id))
            scale = (1.0, .62, .18)[p]
            for offset in range((end-start).days+1):
                day = start+timedelta(days=offset)
                recent = 1.0 + (.35 if offset > 120 and n % 4 == 0 else -.3 if offset > 120 and n % 4 == 1 else 0)
                weekly = 1.15 if day.weekday() in (4, 5, 6) else .92
                units = int(round(daily*scale*recent*weekly*(1+.25*((offset*7+n*5) % 11-5)/5)))
                if units <= 0: continue
                amount = Decimal(price)*units*Decimal('0.93' if provider == 'ozon' else '1')
                db.add(Fact(tenant_id='pa1', account_id=provider, kind='sales', source_id=f'h18:{external}:{day}:sale', external_sku=external,
                    day=day, category='sale', amount=amount, quantity=units, raw={}, payload_hash='0'*64, job_id=job.id))
                if (offset+n*3) % (5 if n in (2, 7, 10) else 13) == 0:
                    back = max(1, units//(3 if n in (2, 7) else 6))
                    db.add(Fact(tenant_id='pa1', account_id=provider, kind='sales', source_id=f'h18:{external}:{day}:return', external_sku=external,
                        day=day, category='return', amount=Decimal(price)*back, quantity=back, raw={}, payload_hash='0'*64, job_id=job.id))


T24_REVIEWS = [
    ('Пришёл раздавленный, коробка порвана, половина зефира в крошку', 1), ('Очень вкусно, возьму ещё! Не приторный', 5),
    ('Батончик сухой, орехов почти нет', 3), ('Сладковато, но для без сахара отлично', 4), ('Курьер опоздал на два дня, звоните +7 916 123-45-67', 2),
    ('Срок годности почти истёк — осталась неделя', 2), ('Мармелад мягкий, вкус ягод настоящий', 5), ('Дорого для такого веса', 3),
    ('В составе мальтит, у меня от него живот болит', 2), ('Нормально', 4), ('Упаковка красивая, на подарок отлично', 5),
    ('Пришёл не тот вкус — заказывала фисташку, а пришла ваниль', 1), ('Шоколад с белым налётом, похоже хранили в тепле', 2),
    ('Текстура как резина, не понравилось', 2), ('Лучший зефир без сахара, что пробовала', 5), ('Цена кусается, но качество хорошее', 4),
    ('Слишком сладкий, даже приторный', 3), ('Коробка мятая, но сам товар целый', 4), ('Где ложка? Как есть десерт без неё', 3),
    ('Вкус химический, сироп чувствуется', 1), ('Доставили быстро, всё целое', 5), ('Мало в упаковке, 4 штуки за такие деньги', 2),
]
T24_EXPENSES = [
    ('ИП Смирнова Анна', 'Оплата по счёту 112 за дизайн карточек, октябрь', 'дизайн карточек', 18000),
    ('ООО «Вайлдберриз»', 'Оплата услуг продвижения по договору 45-ВБ', 'вб продвижение', 25000),
    ('АО «Т-Банк»', 'Комиссия за обслуживание счёта за октябрь', 'комиссия', 990),
    ('ООО «Склад Плюс»', 'Аренда склада, ноябрь 2026', 'склад', 45000),
    ('ООО «СДЭК-Глобал»', 'Доставка поставки до склада Коледино', 'сдэк', 7300),
    ('ИП Козлов', 'Фулфилмент: приёмка и маркировка, акт 77', 'фф козлов', 12400),
    ('ООО «Бухэксперт»', 'Бухгалтерское сопровождение, октябрь', 'бух', 15000),
    ('ООО «Яндекс»', 'Подписка Яндекс 360 на 12 мес.', 'яндекс', 3600),
    ('ООО «Фабрика Сладостей»', 'Оплата по счёту 2041 за зефир, партия 18', 'фабрика', 210000),
    ('Физлицо', 'Перевод по номеру телефона', 'перевод', 5000),
]


def seed_t24(db):
    """Realistic reviews and unassigned journal rows for the T24 gallery."""
    from apps.api.models import SKU
    skus = [s.id for s in db.scalars(select(SKU).where(SKU.tenant_id == 'pa1').order_by(SKU.code))]
    for i, (text, rating) in enumerate(T24_REVIEWS):
        db.add(Review(tenant_id='pa1', source_id=f't24-{i}', channel='WB', sku_id=skus[i % len(skus)], text=text, rating=rating,
                      safety_flag=False, created_at=now()-timedelta(days=i*3)))
    for i, (who, note, label, amount) in enumerate(T24_EXPENSES):
        db.add(OpexEntry(tenant_id='pa1', day=today()-timedelta(days=i*4), period=today().replace(day=1), amount=amount, category=label,
            category_code='', kind='unclassified', direction='out', review=True, counterparty=who, note=note, source={'label': label},
            created_by='local:l12-head'))


engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
if not inspect(engine).has_table('skus'):
    migrate(engine)
    populated.__wrapped__(engine)
    with Session(engine) as db:
        from apps.api.mp_action_models import MPAction
        for action in db.scalars(select(MPAction)): action.kind = 'price'
        for review in db.scalars(select(Review)): review.channel = 'WB'
        for short, roles in [('head', ['head']), ('manager', ['marketplace_manager']), ('admin', ['admin'])]:
            identity = 'l12-'+short
            db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, roles=roles,
                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
            db.add(Employee(id='l12-employee-'+short, tenant_id='pa1', subject='local:'+identity,
                name={'head': 'Руководитель', 'manager': 'Менеджер', 'admin': 'Администратор'}[short], roles=roles, active=True))
            if short != 'manager':
                db.add(CashPayrollGrant(tenant_id='pa1', subject_hash=sha256(('local:'+identity).encode()).hexdigest(), source_ref='L12 synthetic fixture'))
            db.add(AIBudget(tenant_id='pa1', scope='user', scope_key=user_key('local:'+identity), monthly_limit=100, monthly_limit_units=1000000))
        db.get(Task, 'task').assignee_id = 'l12-employee-manager'
        for code, task in ai_jobs.TASKS.items():
            db.add(AIRouteConfig(tenant_id='pa1', task_code=code, data_class=task.data_class, provider='local_fixture', model='local-test',
                region='local', enabled=True, timeout_seconds=600, retries=0, version=1))
            db.add(AIBudget(tenant_id='pa1', scope='task', scope_key=code, monthly_limit=100, monthly_limit_units=1000000))
        db.add(AIBudget(tenant_id='pa1', scope='tenant', scope_key='*', monthly_limit=1000, monthly_limit_units=10000000))
        db.add(OpexEntry(tenant_id='pa1', day=today(), period=today().replace(day=1), amount=1000, category='зюзюбрик',
            category_code='', kind='unclassified', direction='out', source={'label': 'зюзюбрик'}, created_by='local:l12-head'))
        end = today()-timedelta(days=1)
        for row in db.scalars(select(FactSKUDay).where(FactSKUDay.tenant_id == 'pa1')):
            if row.grain == 'offer':
                row.units = 9 if (end-row.day).days % 2 else 11
                row.revenue_operational = row.units*100
            row.seller_units = row.units
            row.seller_amount = row.units*100
            row.buyer_amount = row.units*90
        for provider in ('wb', 'ozon', 'ym'):
            for offset in range((end-date(2026, 11, 13)).days):
                day = date(2026, 11, 14)+timedelta(days=offset)
                for grain, offer, sku in [('provider', '', None), ('offer', '1', 'sku')]:
                    values = {k: Decimal(0) for k in FACT_METRICS}
                    units = 30 if day == end else 9 if (end-day).days % 2 else 11
                    if grain == 'offer': values.update(units=units, revenue_operational=units*100, revenue=1000)
                    db.add(FactSKUDay(tenant_id='pa1', day=day, provider=provider, account_id=provider, sku_id=sku,
                        offer=offer, grain=grain, seller_units=values['units'], seller_amount=values['units']*100,
                        buyer_amount=values['units']*90, complete_mask=sum(BITS.values()), **values))
        seed_h18(db)
        seed_t24(db)
        for row in db.scalars(select(FactSKUDay).where(FactSKUDay.tenant_id == 'pa1', FactSKUDay.provider.in_(('ozon', 'ym')), FactSKUDay.grain == 'offer')):
            row.ads = Decimal('12.50') if row.provider == 'ozon' else Decimal('3.10')
            row.orders_units = (row.units or 0) + 1
        db.commit()

# Explicit synthetic price read model; the production implementation is exercised by pytest.
price_advice.price_preview_v2.preview = lambda *args: {'name': 'Товар sku', 'channels': [{'provider': 'wb', 'name': 'WB',
    'current_price': '100', 'seller_price': '100', 'buyer_price': '90', 'cost': '40', 'realised': '1', 'keep': '.8', 'fixed': '10', 'complete': True}], 'history': []}

# Synthetic weekly read model with long, realistic reasons; production weekly
# signals are exercised by pytest. The decision table uses the real observations.
from apps.api.services import signals_v2


def h18_weekly(db, user):
    end = today()-timedelta(days=1)
    head = lambda i: {'id': H18_PRODUCTS[i][0], 'name': H18_PRODUCTS[i][1], 'code': 'ST-'+H18_PRODUCTS[i][0].upper(), 'photo_url': None}
    causes = [
        ['Ozon: 100 % остатка в одном регионе (Санкт-Петербург и СЗО) — покупатели в других регионах видят срок доставки 5–7 дней',
         'WB: цена выросла на 12,3 % за неделю', 'Ozon: индекс цены «умеренная» — Ozon показывает товар реже'],
        ['Ozon: дефицит в регионах — Москва, МО и Дальние регионы, Омск, Тюмень', 'Ozon: цена выросла на 12.3 %',
         'Ozon: индекс цены «умеренная» — Ozon показывает реже'],
        ['Ozon: дефицит в регионах — Дальний Восток, Москва, МО и Дальние регионы, Новосибирск', 'WB: реклама остановлена 12.11 — бюджет кампании исчерпан'],
        ['Ozon: дефицит в регионах — Екатеринбург, Москва, МО и Дальние регионы', 'WB: карточка временно скрыта модерацией 13.11 из-за замечания к фото состава'],
        ['Ozon: дефицит в регионах — Москва, МО и Дальние регионы · WB: остаток 6 шт. на 3 дня продаж'],
    ]
    drops = [{**head(i), 'before': str(Decimal(60+i*9)/Decimal(1)), 'after': 30-i*4, 'percent': -40-i*5, 'channels': [], 'causes': causes[i], 'task_id': None}
             for i in range(5)]
    growth = [{**head(i), 'before': str(Decimal(10+i)), 'after': 22+i*3, 'percent': 60+i*10, 'channels': []} for i in (5, 6, 7, 8)]
    stock = lambda i, status: {**head(i), 'provider': 'ozon' if i % 2 else 'wb', 'available': 0 if status == 'out' else 30+i, 'daily': '2.4',
        'top_region': 'Санкт-Петербург и Северо-Западный федеральный округ' if i % 2 else 'Москва, Московская область и Центральный федеральный округ',
        'top_share': '100', 'deficit_regions': ['Москва', 'Екатеринбург', 'Новосибирск'], 'regions_with_stock': 1, 'task_id': None}
    return {'period': {'since': str(end-timedelta(days=6)), 'until': str(end)}, 'config': {'drop_percent': 30, 'min_units': 5},
            'drops': drops, 'growth': growth, 'stockouts': [stock(i, 'out') for i in (9, 10, 11)],
            'own_stock': [stock(i, 'own') for i in range(12)], 'one_region': [stock(i, 'one_region') for i in range(0, 12, 2)], 'missing_stock': []}


signals_v2.overview = h18_weekly


class MockAI:
    name, region = 'local_fixture', 'local'

    async def invoke(self, request, model):
        await asyncio.sleep(float(os.environ.get('T24_AI_DELAY', '0')))
        if request.task_code == 'table_ai_cell':
            from apps.api.services.ai_table_mock import answer
            return ProviderResult(payload=answer(request.input_text), cost=Decimal(0), tokens=1)
        if request.task_code == 'day_summary':
            output = {'headline': 'Данные дня требуют проверки', 'points': ['Проверьте полноту продаж', 'Ответьте на отзывы', 'Начните с назначенных задач'], 'first_step': 'Откройте очередь задач'}
        elif request.task_code in ('review_reply', 'question_answer'):
            output = {'text': 'Спасибо за обратную связь! Мы внимательно изучим ваш комментарий.', 'missing': []}
        elif request.task_code == 'article_suggest':
            output = {'items': [{'label': 'зюзюбрик', 'category_code': 'rent', 'confidence': .9, 'why': 'Проверьте назначение по документу'}]}
        elif request.task_code == 'price_advice':
            output = {'action': 'raise', 'provider': 'wb', 'price': '110.00', 'expected_effect': 'Эффект неизвестен: мало наблюдений', 'why': 'Проверить цену с учётом расходов', 'risks': ['Спрос может снизиться']}
        else:
            output = {'summary': 'Показатели изменились; причина по этим данным неизвестна.', 'drivers': [],
                'next_steps': ['Проверить остатки товара'], 'caveats': ['Для вывода о причине нужны дополнительные наблюдения']}
        return ProviderResult(payload=output, cost=Decimal(0), tokens=1)


class FinishProjection:
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('method') != 'GET' or scope.get('path') == '/v3/events':
            return await self.app(scope, receive, send)
        messages = []
        async def capture(message): messages.append(message)
        await self.app(scope, receive, capture)
        for _ in range(8):
            if not messages or messages[0].get('status') != 503 or (b'retry-after', b'2') not in messages[0].get('headers', []): break
            await refresh_snapshots()
            consumed = False
            async def empty_receive():
                nonlocal consumed
                if not consumed:
                    consumed = True
                    return {'type': 'http.request', 'body': b'', 'more_body': False}
                await asyncio.Future()
            messages = []
            await self.app(dict(scope), empty_receive, capture)
        for message in messages: await send(message)


snapshot_lock = asyncio.Lock()


async def refresh_snapshots():
    async with snapshot_lock:
        with Session(engine) as db:
            pending = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(PlatformReadSnapshot).where(PlatformReadSnapshot.requested_at.is_not(None)))]
        for key in pending:
            try:
                await asyncio.to_thread(platform_snapshots.refresh, engine, key)
            except HTTPException as error:
                if error.status_code != 503: raise


app.add_middleware(FinishProjection)


@asynccontextmanager
async def lifespan(app):
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    async def loop():
        sessions = sessionmaker(bind=engine)
        while not (directory/'stop').exists():
            await refresh_snapshots()
            with sessions() as db: identity = ai_jobs.claim(db)
            if identity: await ai_jobs.run(sessions, {'local_fixture': MockAI()}, identity)
            await asyncio.sleep(.1)
        server.should_exit = True
    task = asyncio.create_task(loop())
    try: yield
    finally:
        task.cancel()
        try: await task
        except asyncio.CancelledError: pass
        engine.dispose()


app.router.lifespan_context = lifespan
import uvicorn
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13221, log_level='warning', access_log=False))
server.run()
