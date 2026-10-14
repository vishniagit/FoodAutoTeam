"""New products from idea to launch on one screen: ideas, the committee, launch
requests and draft products with what is still missing before they go to work.
Read-only; actions go through the idea, launch request and approval endpoints."""
from decimal import Decimal
from sqlalchemy import select
from ..models import SKU, Approval
from ..security import permissions
from ..workspace_models import Idea, ProductLink, ProductPolicy, DesignProject
from ..sku_launch_models import SKULaunchRequest as Request
from ..sample_models import SupplierSample
from ..packaging_models import PackagingLabel
from .operations import unit_economics, sku_required_systems

STAGES = (('idea', 'Идеи'), ('committee', 'На комитете'), ('approved', 'Утверждены'), ('request', 'Заявка на запуск'), ('draft', 'Готовим к запуску'))
SYSTEMS = {'onec': '1С', 'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}


def num(value):
    return f'{Decimal(value):,.2f}'.replace(',', ' ').replace('.', ',').removesuffix(',00')


def idea_item(i, request=None):
    e = unit_economics(i.price, i.cost, i.fees_pct)
    margin = Decimal(e['margin_pct'])
    facts = [('Цена', num(i.price)+' ₽'), ('Себестоимость', num(i.cost)+' ₽'), ('Маржа', num(margin)+' %')]
    stage, next_step = {'draft': ('idea', 'Отправить на комитет' if margin >= i.min_margin_pct else f'Маржа ниже {num(i.min_margin_pct)} % — пересчитать цену или себестоимость'),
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


def listing(db, user):
    tenant = user['tenant_id']
    ideas = list(db.scalars(select(Idea).where(Idea.tenant_id == tenant).order_by(Idea.created_at.desc())))
    requests = list(db.scalars(select(Request).where(Request.tenant_id == tenant)))
    titles = {i.id: i.title for i in ideas}
    requested = {(r.idea_id, r.idea_version) for r in requests if r.status != 'rejected'}
    items = [idea_item(i) for i in ideas if i.status in ('draft', 'committee') or (i.status == 'approved' and (i.id, i.version) not in requested)]
    items += [request_item(r, titles.get(r.idea_id, '')) for r in requests if r.status in ('pending', 'approved')]
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status == 'draft').order_by(SKU.name)):
        checks, next_step, approval = readiness(db, tenant, sku)
        items.append({'kind': 'draft', 'id': sku.id, 'title': sku.name, 'stage': 'draft', 'next': next_step, 'version': sku.version, 'code': sku.code,
                      'approval': approval, 'checks': checks, 'done': sum(c['done'] for c in checks), 'total': len(checks)})
    allowed = permissions(user)
    return {'stages': [{'key': k, 'label': label, 'count': sum(1 for i in items if i['stage'] == k)} for k, label in STAGES], 'items': items,
            'rejected': sum(1 for i in ideas if i.status == 'rejected'), 'launched': sum(1 for r in requests if r.status == 'draft_created'),
            'can': {'ideas': 'ideas.write' in allowed, 'decide': bool(set(user['roles']) & {'head', 'admin'}),
                    'launch': 'catalog.write' in allowed and bool(set(user['roles']) & {'product_manager', 'head', 'admin'})}}
