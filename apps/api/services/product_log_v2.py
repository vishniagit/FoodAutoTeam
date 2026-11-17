"""What happened to a product and who did it, from the audit log: data edits,
cost, marketplace cards linked, packaging confirmed, merges, archive."""
from decimal import Decimal, InvalidOperation
from sqlalchemy import or_, select
from ..models import Audit
from ..security import ROLES, permissions
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer
from ..workspace_models import Employee
from .sla import utc

LIMIT = 100
FIELDS = {'name': 'Название', 'category': 'Категория', 'brand': 'Бренд', 'ean': 'Штрихкод', 'price': 'Цена', 'cost': 'Себестоимость',
          'channels': 'Площадки', 'status': 'Статус', 'stock': 'Остаток', 'is_bundle': 'Комплект'}
ACTIONS = ('catalog.created', 'catalog.updated', 'catalog.archived', 'catalog.paused', 'catalog.restored', 'catalog.cost_updated', 'assortment.sku_created',
           'assortment.demo_archived', 'assortment.offer_linked', 'marketplace.offer_linked', 'assortment.offer_confirmed',
           'assortment.products_merged', 'sku.bundle_updated', 'food_spec.updated')
SYSTEM = {'system:assortment': 'импорт ассортимента', 'system:marketplace-cron': 'загрузка с площадок'}
PACKAGING = {'single': 'штука', 'pack': 'упаковка', 'bundle': 'комплект'}


def shown(value):
    if value in (None, '', []): return '—'
    if isinstance(value, bool): return 'да' if value else 'нет'
    if isinstance(value, list): return ', '.join(map(str, value))
    return str(value)


def rub(value):
    try: return f'{Decimal(str(value)):,.2f}'.replace(',', ' ').replace('.', ',')+' ₽'
    except (InvalidOperation, ValueError): return shown(value)


def who(actor, people):
    if actor in people: return people[actor]
    if actor in SYSTEM: return SYSTEM[actor]
    if actor.startswith('system:'): return 'система'
    if actor.startswith('demo:'): return ROLES.get(actor[5:], actor[5:])+' (демо)'
    return actor


def changes(db, user, sku_id):
    tenant, finance = user['tenant_id'], 'finance.read' in permissions(user)
    about = or_(*(Audit.detail[key].as_string() == sku_id for key in ('id', 'sku_id', 'source_id', 'target_id')))
    rows = list(db.scalars(select(Audit).where(Audit.tenant_id == tenant, Audit.action.in_(ACTIONS), about)
                           .order_by(Audit.created_at.desc(), Audit.id.desc()).limit(LIMIT+1)))
    more, rows = len(rows) > LIMIT, rows[:LIMIT]
    people = {e.subject: e.name for e in db.scalars(select(Employee).where(Employee.tenant_id == tenant, Employee.subject.is_not(None)))}
    ids = {r.detail.get('offer_id') for r in rows if r.detail.get('offer_id')}
    offers = {o.id: o for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.id.in_(ids)))} if ids else {}
    providers = {a.id: a.provider for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}

    def card(offer_id):
        o = offers.get(offer_id)
        if not o: return 'площадки'
        name = {'wb': 'WB', 'ozon': 'Ozon'}.get(providers.get(o.account_id), providers.get(o.account_id) or 'площадки')
        return f'{name} {o.external_sku}'+(f' (арт. {o.article})' if o.article and o.article != o.external_sku else '')

    items = []
    for r in rows:
        d, text, lines = r.detail, None, []
        if r.action == 'catalog.updated':
            value = lambda k, x: rub(x) if k in ('price', 'cost') and x not in (None, '') else shown(x)
            lines = [f'{FIELDS.get(k, k)}: {value(k, v.get("before"))} → {value(k, v.get("after"))}' for k, v in (d.get('changes') or {}).items()
                     if isinstance(v, dict) and (finance or k != 'cost')]
            if not lines: continue
            text = 'Изменены данные'
        elif r.action == 'catalog.cost_updated':
            if not finance: continue
            text, lines = 'Изменена себестоимость', [f'{rub(d.get("before"))} → {rub(d.get("after"))}']
        elif r.action in ('catalog.created', 'assortment.sku_created'):
            text = 'Товар создан' + (' из карточки '+card(d['offer_id']) if d.get('offer_id') else '')
        elif r.action in ('catalog.archived', 'assortment.demo_archived'): text = 'Выведен' + why(r.detail)
        elif r.action == 'catalog.paused': text = 'Поставлен на паузу' + why(r.detail)
        elif r.action == 'catalog.restored': text = 'Возвращён в работу'
        elif r.action in ('assortment.offer_linked', 'marketplace.offer_linked'):
            text = 'Привязана карточка '+card(d.get('offer_id'))
            if d.get('method') == 'ean': lines = ['по штрихкоду']
        elif r.action == 'assortment.offer_confirmed':
            text = 'Подтверждена упаковка в карточке '+card(d.get('offer_id'))
            lines = [f'{d.get("unit_factor")} шт. в карточке'+(f', {PACKAGING.get(d["packaging"], d["packaging"])}' if d.get('packaging') else '')]
        elif r.action == 'assortment.products_merged':
            moved = len(d.get('offers') or [])
            text = (f'Объединён с копией {d.get("source_code")}: перенесено карточек площадок — {moved}' if d.get('target_id') == sku_id
                    else f'Объединён в товар {d.get("target_code")}, эта копия в архиве')
        elif r.action == 'sku.bundle_updated': text = 'Изменён состав комплекта'
        elif r.action == 'food_spec.updated':
            text, lines = 'Изменены пищевые данные', [', '.join(d.get('changed_fields') or [])] if d.get('changed_fields') else []
        items.append({'id': r.id, 'at': utc(r.created_at).isoformat(), 'text': text, 'lines': lines, 'who': who(r.actor, people)})
    return {'items': items, 'more': more}


def why(detail):
    from .sku_lifecycle import REASONS
    detail = detail or {}
    parts = [REASONS.get(detail.get('reason'))] + [detail.get('note')]
    if detail.get('resume_on'): parts.append('вернуть ' + '.'.join(reversed(detail['resume_on'].split('-'))))
    parts = [p for p in parts if p]
    return (': ' + '; '.join(parts)) if parts else ''
