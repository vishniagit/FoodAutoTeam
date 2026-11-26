"""New products from idea to launch on one screen: ideas, the committee, launch
requests, draft products with what is still missing before they go to work,
and the start of sales.

Start of sales: a product whose first marketplace sale was within the last 90
days (known only once sales are loaded for 4 weeks before it), or one made
from a launch request that has not sold yet. For each: the first and last
sale, units on each marketplace, the last 2 weeks against the 2 before, stock
on the marketplace warehouses (a product sold from the seller's own
warehouse is not out of stock; stock lying on Ozon's warehouses that Ozon
does not sell — blocked, waiting to be taken back, defective — is named, from
stuck_v2, since it explains a stop better than «ran out»), and the next step — waiting for the first
sale (why: no card, no stock), sales stopped (none for 2 weeks), falling
(the last 2 weeks under 70 % of the 2 before), selling on
one marketplace only, or the first weeks going. Units only: the pipeline is
for product people, money stays on the sales screens.

Every earlier stage says how many days the item has been there and is marked
stuck after the usual time: an idea 14 days, the committee 7, a launch
request 3, preparing a draft 30.
Read-only; actions go through the idea, launch request and approval endpoints."""
from . import calc_settings
from ..security import effective_roles
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select, func, case
from ..models import SKU, Approval
from ..security import permissions
from ..workspace_models import Idea, ProductLink, ProductPolicy, DesignProject
from ..sku_launch_models import SKULaunchRequest as Request
from ..sample_models import SupplierSample
from ..packaging_models import PackagingLabel
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from .operations import unit_economics, sku_required_systems
from .marketplace_reports import today as moscow_today
from .sla import utc
from ..models import now
from .offer_units import confirmed_factor, add_known

STAGES = (('idea', 'Идеи'), ('committee', 'На комитете'), ('approved', 'Утверждены'), ('request', 'Заявка на запуск'), ('draft', 'Готовим к запуску'), ('selling', 'Старт продаж'))
NAMES = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
SYSTEMS = {'onec': '1С', 'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}


def num(value):
    return f'{Decimal(value):,.2f}'.replace(',', ' ').replace('.', ',').removesuffix(',00')


def idea_item(i, request=None):
    e = unit_economics(i.price, i.cost, i.fees_pct)
    margin = Decimal(e['margin_pct'])
    facts = [('Цена', num(i.price)+' ₽'), ('Себестоимость', num(i.cost)+' ₽'), ('Маржа', num(margin)+' %')]
    stage, next_step = {'draft': ('idea', 'Отправить на комитет' if margin >= i.min_margin_pct else f'Предварительная маржа ниже ориентира {num(i.min_margin_pct)} % — обсудите экономику на комитете'),
                        'committee': ('committee', 'Решение руководителя'),
                        'approved': ('approved', 'Подготовить заявку на запуск')}[i.status]
    return {'kind': 'idea', 'id': i.id, 'title': i.title, 'concept': i.concept, 'stage': stage, 'next': next_step, 'version': i.version,
            'price': str(i.price), 'cost': str(i.cost), 'margin_ok': margin >= i.min_margin_pct, 'facts': [{'label': k, 'value': v} for k, v in facts]}


def request_item(r, idea_title):
    p = r.product or {}
    return {'kind': 'request', 'id': r.id, 'title': p.get('name') or idea_title, 'stage': 'request', 'status': r.status, 'version': r.version,
            'next': 'Одобрить заявку' if r.status == 'pending' else 'Создать черновик товара', 'idea_title': idea_title,
            'facts': [{'label': 'Код', 'value': r.internal_code}, {'label': 'Заявка', 'value': 'ждёт одобрения' if r.status == 'pending' else 'одобрена'}]}


def readiness(db, tenant, sku):
    """What a draft still needs before approval puts it to work."""
    links = set(db.scalars(select(ProductLink.system).where(ProductLink.tenant_id == tenant, ProductLink.sku_id == sku.id, ProductLink.status == 'confirmed')))
    missing = [SYSTEMS.get(s, s) for s in sorted(sku_required_systems(sku) - links)]
    policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id == sku.id))
    samples = [s.status for s in db.scalars(select(SupplierSample).where(SupplierSample.tenant_id == tenant, SupplierSample.sku_id == sku.id))]
    designs = [d.status for d in db.scalars(select(DesignProject).where(DesignProject.tenant_id == tenant, DesignProject.sku_id == sku.id))]
    labels = [l.status for l in db.scalars(select(PackagingLabel).where(PackagingLabel.tenant_id == tenant, PackagingLabel.sku_id == sku.id))]
    approval = db.scalar(select(Approval).where(Approval.tenant_id == tenant, Approval.object_type == 'sku', Approval.object_id == sku.id).order_by(Approval.created_at.desc()))
    sample = 'принят' if 'accepted' in samples else 'на оценке' if samples and set(samples) - {'rejected'} else 'отклонён' if samples else None
    design = 'утверждён' if 'approved' in designs else 'в работе' if designs else None
    checks = [
        ('Образец от поставщика', 'accepted' in samples, sample or 'не заказан', f'/products/samples?sku={sku.id}'),
        ('Дизайн упаковки', 'approved' in designs, design or 'не начат', '/products/designer'),
        ('Этикетка', 'approved' in labels, 'утверждена' if 'approved' in labels else 'черновик' if labels else 'нет', f'/products/{sku.id}/documents'),
        ('Штрихкод EAN', bool(sku.ean), sku.ean or 'нет', '/products/fill'),
        ('Себестоимость', bool(sku.cost), num(sku.cost)+' ₽' if sku.cost else 'нет', '/products/costs'),
        ('Связи с 1С и площадками', not missing, 'все подтверждены' if not missing else 'нет: '+', '.join(missing), f'/products/{sku.id}/channels'),
        ('Маркировка и ветконтроль', bool(policy) and policy.is_marked is not None and policy.is_vet_controlled is not None, 'указаны' if policy and policy.is_marked is not None and policy.is_vet_controlled is not None else 'не указаны', f'/products/{sku.id}/data'),
    ]
    items = [{'label': k, 'done': ok, 'value': v, 'href': h} for k, ok, v, h in checks]
    pending = approval and approval.status == 'pending'
    todo = [i for i in items if not i['done']]
    next_step = ('Ждёт согласования' if pending else 'Отправить на согласование') if not todo else todo[0]['label']+': '+todo[0]['value']
    return items, next_step, (approval.status if approval else None)


def days_word(n):
    t, h = n % 10, n % 100
    return f'{n} ' + ('день' if t == 1 and h != 11 else 'дня' if 2 <= t <= 4 and not 12 <= h <= 14 else 'дней')


def aged(item, since, stale):
    """Days at the stage and whether that is longer than usual."""
    days = max(0, (utc(now())-utc(since)).days) if since else 0
    item['days'] = days
    item['stale'] = item['stage'] in stale and days > stale[item['stage']]
    return item


def launches(db, tenant, waiting):
    launch_days, history_days, quiet_days = (calc_settings.get(db, tenant, f'launch.{key}')
                                              for key in ('days', 'history_days', 'quiet_days'))
    """Products at the start of sales; waiting — products made from launch requests: {sku_id: request}."""
    today = moscow_today()
    accounts = {a.id: a.provider for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    offers = {(o.account_id, o.external_sku): o for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None)))}
    first_loaded = db.scalar(select(func.min(Fact.day)).where(Fact.tenant_id == tenant, Fact.kind == 'sales'))
    recent, before = today-timedelta(days=quiet_days), today-timedelta(days=2*quiet_days)
    sales = {}
    for account_id, external, first, last, units, units_recent, units_before in db.execute(select(
            Fact.account_id, Fact.external_sku, func.min(Fact.day), func.max(Fact.day), func.sum(Fact.quantity),
            func.sum(case((Fact.day > recent, Fact.quantity), else_=0)), func.sum(case(((Fact.day > before) & (Fact.day <= recent), Fact.quantity), else_=0))).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale').group_by(Fact.account_id, Fact.external_sku)):
        offer = offers.get((account_id, external))
        if not offer or account_id not in accounts: continue
        factor = confirmed_factor(offer)
        s = sales.setdefault(offer.sku_id, {'first': first, 'last': last, 'channels': {}, 'recent': 0, 'before': 0, 'complete': True})
        s['first'], s['last'] = min(s['first'], first), max(s['last'], last)
        provider = accounts[account_id]
        s['complete'] &= factor is not None
        s['channels'][provider] = add_known(s['channels'].get(provider, 0), (units or 0)*factor if factor is not None else None)
        s['recent'] = add_known(s['recent'], (units_recent or 0)*factor if factor is not None else None)
        s['before'] = add_known(s['before'], (units_before or 0)*factor if factor is not None else None)
    # A first sale counts only when sales were loaded for 4 weeks before it.
    floor = max(today-timedelta(days=launch_days), first_loaded+timedelta(days=history_days)) if first_loaded else None
    ids = {k for k, s in sales.items() if floor and s['first'] >= floor} | set(waiting)
    if not ids: return []
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(ids), SKU.status == 'active'))}
    cards = {}
    for (account_id, _), o in offers.items():
        if o.sku_id in skus and account_id in accounts: cards.setdefault(o.sku_id, set()).add(accounts[account_id])
    from . import stock_v2
    stock = {}
    for p in stock_v2.overview(db, {'tenant_id': tenant, 'roles': [], 'id': 'system:pipeline'})['products']:
        if p['id'] in skus: stock.setdefault(p['id'], {})[p['provider']] = p
    from . import stuck_v2
    stuck = {p['id']: p['kinds'] for p in stuck_v2.report(db, {'tenant_id': tenant, 'roles': [], 'id': 'system:pipeline'})['items'] if p['id'] in skus}
    kind_names = {k: n.lower() for k, _, n, _ in stuck_v2.KINDS}
    connected = sorted(set(accounts.values()), key=lambda p: list(NAMES).index(p) if p in NAMES else 9)
    items = []
    for sku_id, sku in skus.items():
        s, have, st = sales.get(sku_id), cards.get(sku_id, set()), stock.get(sku_id, {})
        on_hand = {p: v['available'] for p, v in st.items()}
        # Sold from the seller's own warehouse this week: stocked, just not on the marketplace's.
        own = {p for p, v in st.items() if v['status'] == 'own'}
        stocked = any(on_hand.values()) or bool(own)
        stock_text = ' · '.join(f'{NAMES.get(p, p)} ' + ('со своего склада' if p in own else f'{on_hand[p]} шт.' if on_hand[p] is not None else 'количество не подтверждено') for p in connected if p in on_hand) or 'нет'
        facts, tone = [], 'neutral'
        held = {k: u for k, u in stuck.get(sku_id, {}).items() if u and k in ('blocked', 'return', 'defect', 'docs')}
        held_text = ', '.join(f'{kind_names.get(k, k)} — {u} шт.' for k, u in held.items())
        if not s:
            status = 'waiting'
            missing = [NAMES.get(p, p) for p in connected if p not in have]
            if not have: next_step = 'Свяжите товар с карточками площадок — без них продаж не будет'
            elif not stocked: next_step = 'Отгрузите товар на склады площадок или продавайте со своего склада'
            else: next_step = 'Товар на складах есть, продаж нет — проверьте карточку, цену и рекламу'
            facts = [('Продажи', 'ещё не было'), ('Карточки', ', '.join(NAMES.get(p, p) for p in connected if p in have) or 'нет'), ('Доступно к продаже', stock_text)]
            if missing and have: facts.append(('Нет карточки', ', '.join(missing)))
            tone, since = 'warning', None
        else:
            days, quiet = (today-s['first']).days, (today-s['last']).days
            units = sum(s['channels'].values()) if s['complete'] else None
            sold = ' · '.join(f'{NAMES.get(p, p)} {s["channels"][p]}' for p in connected if s['channels'].get(p))
            facts = [('Первая продажа', f'{s["first"]:%d.%m}, {days_word(days)} назад'), ('Продано', f'{units} шт. ({sold})' if len(s['channels']) > 1 else f'{units} шт.'),
                     (f'За {days_word(quiet_days)}' if quiet_days != 14 else 'За 2 недели', f'{s["recent"]} шт.' + (f', до этого {s["before"]}' if days >= 2*quiet_days else '')), ('Доступно к продаже', stock_text)]
            selling = {p for p, u in s['channels'].items() if u}
            others = [NAMES.get(p, p) for p in connected if p not in selling]
            if not s['complete']:
                status, tone = 'unknown', 'warning'
                next_step = 'Проверьте комплектацию предложений — количество продаж и запас в единицах товара не подтверждены'
                facts = [('Первая продажа', f'{s["first"]:%d.%m}'), ('Продано', 'Количество не подтверждено'), ('Доступно к продаже', stock_text)]
            elif quiet >= quiet_days:
                status, tone = 'stalled', 'error'
                out = all(not on_hand.get(p) and p not in own for p in selling)
                next_step = f'Продажи остановились {days_word(quiet)} назад — ' + (
                    f'на складах Ozon товар есть, но Ozon его не продаёт ({held_text}): причина в кабинете Ozon, в разделе остатков' if held else
                    'товар закончился на складах площадок: пополните, если товар оставляем, или выводите его' if out else
                    'проверьте карточку, цену, отзывы и рекламу; если спроса нет — решите, оставлять ли товар')
            elif others:
                status = 'one_channel'
                lacking = [NAMES.get(p, p) for p in connected if p not in have]
                next_step = f'Продаётся только на {", ".join(NAMES.get(p, p) for p in connected if p in selling)}' + (f' — заведите карточку на {", ".join(lacking)}' if lacking else f' — на {", ".join(others)} продаж нет: проверьте запас и карточку там')
            elif days >= 2*quiet_days and s['before'] and s['recent']*10 < s['before']*7:
                status, tone = 'falling', 'warning'
                next_step = f'Продажи падают: {s["recent"]} шт. за 2 недели против {s["before"]} — проверьте отзывы, цену и запас'
            else:
                status, tone = 'going', 'success'
                next_step = 'Первые недели идут — следите за отзывами и запасом' + ('' if stocked else '; на складах площадок товара нет, пополните')
            if held: facts.append(('Ozon не продаёт', held_text))
            since = s['first']
        complete = (s is None or s['complete']) and all(v.get('quantity_complete', True) for v in st.values())
        if not complete:
            status, tone = 'unknown', 'warning'
            next_step = 'Проверьте комплектацию и актуальность остатков — рекомендации по запасу предварительные'
        items.append({'kind': 'launch', 'id': sku_id, 'title': sku.name, 'code': sku.code, 'stage': 'selling', 'status': status, 'tone': tone, 'next': next_step,
                      'version': sku.version, 'first_sale': str(s['first']) if s else None, 'days': (today-since).days if since else None, 'stale': False,
                      'from_request': sku_id in waiting, 'quantity_complete': complete, 'facts': [{'label': k, 'value': v} for k, v in facts]})
    order = {'unknown': -1, 'stalled': 0, 'waiting': 1, 'falling': 2, 'one_channel': 3, 'going': 4}
    items.sort(key=lambda i: (order[i['status']], -(i['days'] or 0), i['title']))
    return items


def listing(db, user):
    tenant = user['tenant_id']
    stale = {stage: calc_settings.get(db, tenant, f'launch.stale_{stage}') for stage, _ in STAGES if stage != 'selling'}
    ideas = list(db.scalars(select(Idea).where(Idea.tenant_id == tenant).order_by(Idea.created_at.desc())))
    requests = list(db.scalars(select(Request).where(Request.tenant_id == tenant)))
    titles = {i.id: i.title for i in ideas}
    requested = {(r.idea_id, r.idea_version) for r in requests if r.status != 'rejected'}
    items = [aged(idea_item(i), i.updated_at, stale) for i in ideas if i.status in ('draft', 'committee') or (i.status == 'approved' and (i.id, i.version) not in requested)]
    items += [aged(request_item(r, titles.get(r.idea_id, '')), r.updated_at, stale) for r in requests if r.status in ('pending', 'approved')]
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status == 'draft').order_by(SKU.name)):
        checks, next_step, approval = readiness(db, tenant, sku)
        items.append(aged({'kind': 'draft', 'id': sku.id, 'title': sku.name, 'stage': 'draft', 'next': next_step, 'version': sku.version, 'code': sku.code,
                           'approval': approval, 'checks': checks, 'done': sum(c['done'] for c in checks), 'total': len(checks)}, sku.created_at, stale))
    selling = launches(db, tenant, {r.sku_id: r for r in requests if r.status == 'draft_created' and r.sku_id})
    items += selling
    allowed = permissions(user)
    return {'stages': [{'key': k, 'label': label, 'count': sum(1 for i in items if i['stage'] == k)} for k, label in STAGES], 'items': items,
            'rejected': sum(1 for i in ideas if i.status == 'rejected'), 'launched': sum(1 for r in requests if r.status == 'draft_created'),
            'stuck': sum(1 for i in items if i['stale']), 'selling': {k: sum(1 for i in selling if i['status'] == k) for k in ('unknown', 'going', 'one_channel', 'falling', 'waiting', 'stalled')},
            'launch_days': calc_settings.get(db, tenant, 'launch.days'), 'stale_days': stale,
            'can': {'ideas': 'ideas.write' in allowed, 'decide': bool(effective_roles(user) & {'head', 'admin'}),
                    'launch': 'catalog.write' in allowed and bool(effective_roles(user) & {'product_manager', 'head', 'admin'})}}
