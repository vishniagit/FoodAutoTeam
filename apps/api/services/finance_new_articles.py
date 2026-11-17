"""New articles from the owner's workbooks («ТОНЯ ПП» and other linked sources).

An article name the platform does not know leaves its rows «без статьи» and out of
P&L. Instead of silently waiting, each unknown name gets one task for finance
(«куда отнести?») with a suggestion; the task closes by itself once a rule maps
the name (cash_rules.save). Nothing is classified automatically here.
"""
from difflib import SequenceMatcher

from sqlalchemy import select

from ..models import Task
from . import cash_categories, cash_rules
from .cash_import import classify_plan, normalize
from .operations import exception_task, resolve_task

KIND = 'finance.new_article'
ROLE = 'finance'


def ref(item):
    return f"{item.get('source_id') or '*'}:{item['direction']}:{item['label']}"[:500]


def suggestion(db, user, label, direction):
    """Best guess for an unknown article name: a built-in alias or prefix, then the
    closest existing article name. Returns None when nothing is convincing."""
    allowed = {c['code']: c for c in cash_categories.dictionary(db, user)
               if cash_categories.allows_direction(c, direction)}
    code, kind = classify_plan(label)
    if code and code in allowed:
        return {'category_code': code, 'kind': allowed[code]['kind'], 'name': allowed[code]['name'],
                'confidence': 0.9, 'why': 'Название совпадает со словарём статей'}
    text = normalize(label)
    best, score = None, 0.0
    for category in allowed.values():
        ratio = SequenceMatcher(None, text, normalize(category['name'])).ratio()
        if normalize(category['name']) in text or text in normalize(category['name']):
            ratio = max(ratio, 0.8)
        if ratio > score:
            best, score = category, ratio
    if best and score >= 0.6:
        return {'category_code': best['code'], 'kind': best['kind'], 'name': best['name'],
                'confidence': round(score, 2), 'why': f'Похоже на статью «{best["name"]}»'}
    return None


def unknown(db, user, source_id=None):
    items = cash_rules.unknown_labels(db, user, source_id)
    tasks = {t.object_ref: t.id for t in db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'],
             Task.source == KIND, Task.status.not_in(['done', 'cancelled'])))}
    for item in items:
        item['suggestion'] = suggestion(db, user, item['label'], item['direction'])
        if item['suggestion'] is None:
            from .article_suggest import lookup
            item['suggestion'] = lookup(db, user, item['label'], item['direction'], item.get('source_id'))
        item['task_id'] = tasks.get(ref(item))
    return items


def sync_tasks(db, user):
    """One open task per unknown article name; tasks of mapped names close."""
    items = cash_rules.unknown_labels(db, user)
    wanted = {ref(item): item for item in items}
    for item_ref, item in wanted.items():
        rows = item['operations'] + item['monthly_plans']
        title = f'Новая статья в таблице: «{item["label"][:80]}» — {rows} строк без статьи. Куда отнести?'
        exception_task(db, user['tenant_id'], KIND, item_ref, title, ROLE, priority='normal', days=2)
    for task in db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'], Task.source == KIND,
                                              Task.status.not_in(['done', 'cancelled']))):
        if task.object_ref not in wanted:
            resolve_task(db, user['tenant_id'], KIND, task.object_ref)
    return len(wanted)
