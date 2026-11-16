"""Project an authorized export onto a user's saved table columns. No source reads."""
import re
from fastapi import HTTPException
from ..platform_models import PlatformUserPrefs


def normalized(label):
    return re.sub(r'[\W_]+', '', str(label).casefold().replace('ё', 'е').replace('₽', ''))


def columns(db, user, table_id, keys, labels=None, *, aliases=None, known=None, default_visible=None):
    row = db.get(PlatformUserPrefs, (user['tenant_id'], user['id']))
    tables = row.prefs.get('tables', {}) if row and isinstance(row.prefs, dict) else {}
    view = tables.get(table_id, {}) if isinstance(tables, dict) else {}
    if not isinstance(view, dict) or not isinstance(view.get('visible'), dict):
        return [key for key in default_visible if key in keys] if default_visible is not None else list(keys)
    visible, order = view['visible'], view.get('order', [])
    order = order if isinstance(order, list) else []
    labels, aliases = labels or {}, aliases or {}
    def identity(key):
        if key in visible or key in order: return key
        candidates = [key, labels.get(key, key), *aliases.get(key, [])]
        return next((saved for saved in [*order, *visible] if any(normalized(saved) == normalized(candidate) for candidate in candidates)), key)
    selected = [key for key in keys if (known is None or key in known) and visible.get(identity(key), True)]
    if not selected:
        raise HTTPException(422, 'Выберите хотя бы один столбец данных для выгрузки')
    # A newly added source column keeps its relative position after the saved columns.
    rank = {key: i for i, key in enumerate(order)}
    return sorted(selected, key=lambda key: rank.get(identity(key), len(order)))
