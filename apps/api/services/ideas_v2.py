"""Ideas registry: every idea with its score broken down by factor, the
economics and the committee decision. Draft ideas can be recalculated here."""
from ..security import effective_roles
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from ..security import permissions
from ..workspace_models import Idea
from ..sku_launch_models import SKULaunchRequest as Request
from .operations import claim, owned
from .audit import log

FACTORS = (('demand_growth', 'Рост спроса', 25), ('competition', 'Слабая конкуренция', 15), ('margin', 'Потенциал маржи', 20),
           ('fit', 'Соответствие бренду', 25), ('social', 'Интерес в соцсетях', 15), ('season_risk', 'Сезонный риск', -20))
STATUS = {'draft': 'Черновик', 'committee': 'На комитете', 'approved': 'Утверждена', 'rejected': 'Отклонена'}
def plain(value):
    # Machine-readable for the page (it formats numbers itself): 192.5, 34.
    return format(Decimal(value).quantize(Decimal('.01')).normalize(), 'f')


LAUNCH = {'pending': 'заявка на запуск ждёт одобрения', 'approved': 'заявка на запуск одобрена', 'draft_created': 'товар заведён'}


def item(i, launch=None, rejected=()):
    from ..domains.growth import idea_dict
    d = idea_dict(i)
    margin = Decimal(d['economics']['margin_pct'])
    factors = [{'key': k, 'label': label, 'weight': w, 'value': str(Decimal(str(i.components.get(k, 0)))), 'points': d['contributions'][k]} for k, label, w in FACTORS]
    same = [r.title for r in rejected if r.id != i.id and r.title.casefold().strip() == i.title.casefold().strip()]
    return {'id': i.id, 'title': i.title, 'concept': i.concept, 'status': i.status, 'status_label': STATUS.get(i.status, i.status), 'reason': i.reason,
            'version': i.version, 'price': str(i.price), 'cost': str(i.cost), 'fees_pct': str(i.fees_pct), 'min_margin_pct': str(i.min_margin_pct),
            'margin': plain(margin), 'profit': plain(d['economics']['profit']), 'margin_ok': margin >= i.min_margin_pct, 'score': d['score'], 'factors': factors,
            'launch': LAUNCH.get(launch.status) if launch else None, 'sku_id': launch.sku_id if launch else None, 'rejected_before': len(same),
            'created_at': i.created_at.isoformat() if i.created_at else None}


def listing(db, user):
    tenant = user['tenant_id']
    ideas = list(db.scalars(select(Idea).where(Idea.tenant_id == tenant)))
    launches = {}
    for r in db.scalars(select(Request).where(Request.tenant_id == tenant, Request.status != 'rejected').order_by(Request.created_at)):
        launches[r.idea_id] = r
    rejected = [i for i in ideas if i.status == 'rejected']
    items = sorted((item(i, launches.get(i.id), rejected) for i in ideas), key=lambda x: Decimal(x['score']), reverse=True)
    from .discovery_selection import idea_sources
    sources = idea_sources(db, user)
    for row in items:
        row['research'] = sources.get(row['id'])
        row['economics_basis'] = 'preliminary_price_cost_commission'
    return {'items': items, 'factors': [{'key': k, 'label': label, 'weight': w} for k, label, w in FACTORS],
            'can': {'edit': 'ideas.write' in permissions(user), 'decide': bool(effective_roles(user) & {'head', 'admin'})}}


def snapshot(i):
    money = {k: f'{Decimal(str(getattr(i, k))):.2f}' for k in ('price', 'cost', 'fees_pct', 'min_margin_pct')}
    return {'title': i.title, 'concept': i.concept, **money, 'components': {k: str(Decimal(str(v)).normalize()) for k, v in (i.components or {}).items()}}


def edit(db, user, idea_id, body):
    i = owned(db, Idea, idea_id, user['tenant_id'])
    committee = None
    if i.committee_managed:
        from .committee_admission import before_edit
        committee = before_edit(db, user, i)
    elif i.status != 'draft': raise HTTPException(422, 'Править можно только черновик идеи; после отправки на комитет оценка фиксируется')
    before = snapshot(i)
    claim(db, i, body.version)
    for k in ('title', 'concept', 'price', 'cost', 'fees_pct', 'min_margin_pct'): setattr(i, k, getattr(body, k))
    i.components = {k: str(Decimal(str(v)).normalize()) for k, v in body.components.items()}
    if committee:
        from .committee_admission import after_edit
        after_edit(db, user, i, committee)
    after = snapshot(i)
    log(db, user, 'idea.updated', {'id': i.id, 'before': {k: v for k, v in before.items() if after[k] != v}, 'after': {k: v for k, v in after.items() if before[k] != v}})
    result = item(i)
    from .discovery_selection import idea_sources
    result['research'] = idea_sources(db, user).get(i.id)
    return result
