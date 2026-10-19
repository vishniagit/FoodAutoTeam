"""Readiness of each product for selling, gathered from the screens that own
each part: food information, quality documents, suppliers and lots. Each
check links to where it is fixed; checks the user may not see are left out."""
from fastapi import HTTPException
from sqlalchemy import select
from ..workspace_models import ContentCard
from ..security import permissions
from . import specs_v2, quality_docs_v2, sourcing_v2, lots_v2


def listing(db, user):
    perms = permissions(user)
    specs = {i['sku_id']: i for i in specs_v2.listing(db, user)['items']}
    docs = {i['sku_id']: i for i in quality_docs_v2.listing(db, user)['items']} if 'compliance.read' in perms else None
    try: sourcing = {i['sku_id']: i for i in sourcing_v2.listing(db, user)['items']}
    except HTTPException: sourcing = None
    lots = {}
    if 'procurement.read' in perms:
        for l in lots_v2.listing(db, user)['items']:
            if l['state'] != 'empty': lots.setdefault(l['sku_id'], []).append(l)
    checks = [('specs', 'Пищевая информация', True), ('documents', 'Документ качества', docs is not None),
              ('primary', 'Основной поставщик', sourcing is not None), ('reserve', 'Резервный поставщик', sourcing is not None),
              ('lots', 'Партии без проблем', 'procurement.read' in perms)]
    content = {}
    if 'content.read' in perms:
        for card in db.scalars(select(ContentCard).where(ContentCard.tenant_id == user['tenant_id'])):
            content.setdefault(card.sku_id, []).append(card)
    items = []
    for sku_id, s in specs.items():
        out = [{'key': 'specs', 'ok': s['state'] == 'complete', 'note': 'заполнена' if s['state'] == 'complete' else ('не хватает: '+', '.join(s['missing_names'])) if s['state'] != 'empty' else 'не заполнена', 'href': f'/products/specs?sku={sku_id}'}]
        if docs is not None:
            d = docs.get(sku_id)
            out.append({'key': 'documents', 'ok': bool(d and d['state'] in ('valid', 'soon')), 'note': d['state_name'].lower() + (f", до {d['until']}" if d and d['until'] else '') if d else 'нет документа', 'href': f'/products/documents?doc={d["documents"][0]["id"]}' if d and d['documents'] else f'/products/documents?sku={sku_id}'})
        if sourcing is not None:
            b = sourcing.get(sku_id)
            primary = next((x for x in (b or {}).get('bindings', []) if x['assignment'] == 'primary' and x['state'] == 'active' and not x['supplier_blocked']), None)
            out.append({'key': 'primary', 'ok': primary is not None, 'note': primary['supplier'] if primary else 'не назначен', 'href': f'/supply/sourcing?sku={sku_id}'})
            out.append({'key': 'reserve', 'ok': bool(b and b['state'] == 'covered'), 'note': 'есть' if b and b['state'] == 'covered' else 'нет', 'href': f'/supply/sourcing?sku={sku_id}'})
        if 'procurement.read' in perms:
            bad = [l for l in lots.get(sku_id, []) if l['state'] in ('expired', 'quarantine', 'soon')]
            out.append({'key': 'lots', 'ok': not bad, 'note': 'проблемных партий нет' if not bad else ', '.join(f"{l['lot']}: {'истёк' if l['state'] == 'expired' else 'карантин' if l['state'] == 'quarantine' else 'скоро истекает'}" for l in bad[:3]),
                        'href': f'/supply/lots?lot={bad[0]["id"]}' if len(bad) == 1 else f'/supply/lots?sku={sku_id}'})
        items.append({'sku_id': sku_id, 'name': s['name'], 'code': s['code'], 'checks': out, 'done': sum(c['ok'] for c in out), 'total': len(out), 'content_ready': any(c.status == 'approved' for c in content.get(sku_id, [])) if 'content.read' in perms else None})
    items.sort(key=lambda i: (i['done']/i['total'] if i['total'] else 1, i['name'].casefold()))
    shown = [(k, n) for k, n, on in checks if on]
    return {'items': items, 'checks': [{'key': k, 'label': n, 'missing': sum(1 for i in items for c in i['checks'] if c['key'] == k and not c['ok'])} for k, n in shown],
            'limited_checks': [n for k, n, on in checks if not on], 'ready': sum(i['done'] == i['total'] for i in items)}
