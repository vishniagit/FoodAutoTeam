"""Quality documents by product: whether each product has a valid declaration or
certificate, how long it is valid and what is missing. A card is approved for a
marketplace only with a valid declaration or certificate. Writes go through
/documents."""
from sqlalchemy import select
from . import calc_settings
from ..domains.product_documents import revision
from ..models import SKU
from ..workspace_models import QualityDocument as Doc
from ..security import permissions
from .recurring_v2 import today

KINDS = {'declaration': 'Декларация', 'certificate': 'Сертификат', 'test_report': 'Протокол испытаний'}
STATE = {'missing': 'Нет документа', 'expired': 'Документ истёк', 'soon': 'Скоро истекает', 'valid': 'Действует', 'future': 'Ещё не действует'}


def listing(db, user):
    soon = calc_settings.get(db, user['tenant_id'], 'documents.quality_soon')
    tenant, day = user['tenant_id'], today()
    docs = {}
    for d in db.scalars(select(Doc).where(Doc.tenant_id == tenant).order_by(Doc.valid_until.desc())):
        docs.setdefault(d.sku_id, []).append(d)
    items = []
    for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived').order_by(SKU.name)):
        own = docs.get(s.id, [])
        main = [d for d in own if d.kind in ('declaration', 'certificate')]
        valid = [d for d in main if d.valid_from <= day <= d.valid_until]
        if valid:
            until = max(d.valid_until for d in valid)
            state = 'soon' if (until-day).days <= soon else 'valid'
        elif any(d.valid_from > day for d in main): state, until = 'future', None
        elif main: state, until = 'expired', max(d.valid_until for d in main)
        else: state, until = 'missing', None
        items.append({'sku_id': s.id, 'name': s.name, 'code': s.code, 'state': state, 'state_name': STATE[state],
                      'until': until.isoformat() if until else None, 'days_left': (until-day).days if until else None,
                      'documents': [{'id': d.id, 'revision': revision(d), 'kind': d.kind, 'kind_name': KINDS.get(d.kind, d.kind), 'number': d.number, 'valid_from': d.valid_from.isoformat(),
                                     'valid_until': d.valid_until.isoformat(), 'file_ref': d.file_ref, 'current': d.valid_from <= day <= d.valid_until} for d in own]})
    rank = {'expired': 0, 'missing': 1, 'soon': 2, 'future': 3, 'valid': 4}
    items.sort(key=lambda i: (rank[i['state']], i['days_left'] if i['days_left'] is not None else 0, i['name'].casefold()))
    return {'items': items, 'summary': {k: sum(i['state'] == k for i in items) for k in STATE}, 'kinds': KINDS, 'soon_days': soon,
            'today': day.isoformat(), 'can': {'write': 'compliance.write' in permissions(user)}}
