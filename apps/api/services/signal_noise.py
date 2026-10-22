"""Debounce stock-outs and aggregate repeated work without hiding its source rows."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from .sla import utc


def stabilize(rule, active, known, existing, instant):
    if rule.code != 'S2': return active, known, 0
    previous = (rule.observations or {}).get('signals', {})
    memory = {}; ready = {}; absent = set(); pending = 0
    for ref in set(active) | set(existing) | set(previous):
        old = previous.get(ref, {})
        try: advance = not old.get('at') or utc(instant) - utc(datetime.fromisoformat(old['at'])) >= timedelta(minutes=5)
        except (TypeError, ValueError): advance = True
        present = int(old.get('present', 0)); missing = int(old.get('missing', 0))
        if advance:
            present, missing = ((present + 1, 0) if ref in active else (0, missing + 1) if ref in known else (0, 0))
        if ref in active:
            if present >= 2 or ref in existing: ready[ref] = active[ref]
            else: pending += 1
        elif ref in known and missing >= 2: absent.add(ref)
        if ref in active or ref in existing or present or missing < 2:
            memory[ref] = {'present': min(present, 2), 'missing': min(missing, 2), 'at': utc(instant).isoformat() if advance else old.get('at')}
    rule.observations = {**(rule.observations or {}), 'signals': memory}
    return ready, absent, pending


def aggregate(rule, active, known, tasks, instant, labels=None):
    """Return grouped candidates, their complete rows and superseded idle refs."""
    groups = {}; replaced = set(); labels = labels or {}
    # An incomplete next snapshot must not silently remove unresolved members.
    for task in tasks:
        if rule.code in ('S9', 'S13'): continue
        for row in (task.sla_snapshot or {}).get('signal_group', {}).get('items', []):
            if row['ref'] not in active and row['ref'] not in known:
                active[row['ref']] = (row['label'], task.priority)
    if rule.code == 'S3' and active:
        week = utc(instant).astimezone(ZoneInfo('Europe/Moscow')).date()
        week -= timedelta(days=week.weekday())
        ongoing = next((t.object_ref for t in tasks if (t.object_ref or '').startswith('week:')), None)
        ref = ongoing or 'week:' + week.isoformat()
        rows = [{'ref': key, 'label': labels.get(key, value[0]), 'href': '/products/' + key + '/sales', 'observed': key in labels} for key, value in sorted(active.items())]
        groups[ref] = {'title': 'Разобрать падение продаж за неделю', 'items': rows, 'week': str(week)}
        replaced = set(active) & {t.object_ref for t in tasks if t.status == 'open' and not any(i.get('done') for i in t.checklist or [])}
        active = {ref: (f'Разобрать падение продаж за неделю · товаров: {len(rows)}', 'high' if any(v[1] == 'high' for v in active.values()) else 'normal')}
    elif rule.code == 'S2' and (len(active) > 20 or any(t.object_ref == 'stock-wave' for t in tasks)) and active:
        rows = [{'ref': key, 'label': labels.get(key, value[0]), 'href': '/supply', 'observed': key in labels} for key, value in sorted(active.items())]
        groups['stock-wave'] = {'title': 'Пополнить остатки на площадках', 'items': rows}
        replaced = set(active) & {t.object_ref for t in tasks if t.status == 'open' and not any(i.get('done') for i in t.checklist or [])}
        active = {'stock-wave': (f'Пополнить остатки на площадках · позиций: {len(rows)}', 'high' if any(v[1] == 'high' for v in active.values()) else 'normal')}
    elif rule.code not in ('S3', 'S9', 'S13') and active and (len(active) > 20 or any(t.object_ref == 'wave:' + rule.code for t in tasks)):
        from .tasks_v2 import LINKS
        from .workspace_signals import CATALOG, source_of
        title = CATALOG[rule.code]['name']; ref = 'wave:' + rule.code
        href = LINKS.get(source_of(rule.code), ('/operations', 'Сигналы'))[0]
        rows = [{'ref': key, 'label': labels.get(key, value[0]), 'observed': key in labels,
                 'href': '/sales/reviews/drafts?review=' + key if rule.code == 'S6' else href} for key, value in sorted(active.items())]
        groups[ref] = {'title': title, 'items': rows}
        active = {ref: (f'{title} · случаев: {len(rows)}', 'high' if any(v[1] == 'high' for v in active.values()) else 'normal')}
    # A grouped task may close only when every row has an observed resolution.
    for task in tasks:
        saved = (task.sla_snapshot or {}).get('signal_group', {})
        refs = {row['ref'] for row in saved.get('items', [])}
        if refs and refs <= known and not refs.intersection(row['ref'] for row in groups.get(task.object_ref, {}).get('items', [])):
            known.add(task.object_ref)
    return active, known, groups, replaced
