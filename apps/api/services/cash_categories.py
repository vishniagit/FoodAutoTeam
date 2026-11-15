"""One cash dictionary and explicit accrual destinations for built-in and custom articles."""
from fastapi import HTTPException
from sqlalchemy import select
from ..opex_models import CashCategory
from .cash_import import CATEGORIES, KINDS
from .operations import claim
from .audit import log

DESTINATIONS = {'opex': {'company_opex', 'advertising', 'fulfillment', 'delivery'},
                'salary': {'company_opex'}, 'financial_expense': {'interest'},
                'other_income': {None, 'sales', 'other_income'}, 'cogs_payment': {None, 'cogs'}}
DEFAULT_PNL = {'ads': 'advertising', 'fulfillment': 'fulfillment', 'delivery': 'delivery', 'interest': 'interest'}


def allows_direction(category, direction):
    return category['direction'] in {'both', direction} or (
        direction == 'in' and category['kind'] in {'opex', 'salary', 'tax', 'financial_expense', 'cogs_payment'})


def default_direction(kind):
    return 'in' if kind in {'marketplace_income', 'other_income'} else 'both' if kind in {'financing', 'transfer'} else 'out'


def default_pnl(code, kind):
    return DEFAULT_PNL.get(code, 'company_opex' if kind in {'opex', 'salary'} else 'interest' if kind == 'financial_expense' else None)


def spec(db, tenant, code):
    row = db.scalar(select(CashCategory).where(CashCategory.tenant_id == tenant, CashCategory.code == code))
    if row:
        return {'code': row.code, 'name': row.name, 'kind': row.kind, 'direction': row.direction,
                'pnl_code': row.pnl_code if row.pnl_code is not None else default_pnl(row.code, row.kind),
                'version': row.version, 'active': row.active}
    if code in CATEGORIES:
        name, kind, _ = CATEGORIES[code]
        return {'code': code, 'name': name, 'kind': kind, 'direction': default_direction(kind),
                'pnl_code': default_pnl(code, kind), 'version': 0, 'active': True}
    return None


def dictionary(db, user):
    from .cash_ledger import can_payroll
    codes = set(CATEGORIES)
    codes.update(db.scalars(select(CashCategory.code).where(CashCategory.tenant_id == user['tenant_id'])))
    payroll = can_payroll(db, user)
    return [item for code in sorted(codes) if (item := spec(db, user['tenant_id'], code))
            and item['active'] and (payroll or item['kind'] != 'salary')]


def validate_spec(kind, direction, pnl_code):
    if kind not in KINDS - {'unclassified'} or direction not in {'in', 'out', 'both'}:
        raise HTTPException(422, 'Выберите назначение и направление статьи')
    if direction != default_direction(kind):
        raise HTTPException(422, 'Направление статьи не соответствует её назначению')
    allowed = DESTINATIONS.get(kind, {None})
    if pnl_code not in allowed:
        raise HTTPException(422, 'Статья должна использовать допустимое назначение P&L или денежный учёт')


def save(db, user, values, code=None):
    from .cash_ledger import payroll_required, ledger_lock
    from ..security import permissions
    if 'finance.write' not in permissions(user): raise HTTPException(403, 'Недостаточно прав')
    ledger_lock(db,user['tenant_id'])
    kind = values['kind']
    if kind == 'salary': payroll_required(db, user)
    direction = values.get('direction') or default_direction(kind)
    pnl_code = values.get('pnl_code') or default_pnl(code or values['code'], kind)
    validate_spec(kind, direction, pnl_code)
    current = spec(db, user['tenant_id'], code or values['code'])
    if code is None and current: raise HTTPException(409, 'Код статьи уже существует')
    row = db.scalar(select(CashCategory).where(CashCategory.tenant_id == user['tenant_id'], CashCategory.code == code).with_for_update()) if code else None
    if code:
        if current is None: raise HTTPException(404, 'Статья не найдена')
        if values.get('version') != current['version']: raise HTTPException(409, 'Статья изменилась; обновите справочник')
        if current['kind'] == 'salary': payroll_required(db, user)
        if kind != current['kind'] or pnl_code != current['pnl_code']:
            raise HTTPException(422, 'Для нового учётного назначения создайте отдельную статью; существующая история сохраняется')
    if row:
        claim(db, row, values['version'])
        row.name = values['name']; row.active = values.get('active', True)
    else:
        row = CashCategory(tenant_id=user['tenant_id'], code=code or values['code'], name=values['name'],
                           kind=kind, direction=direction, pnl_code=pnl_code, active=values.get('active', True))
        db.add(row)
    db.flush()
    log(db, user, 'cash.category_saved', {'id': row.id, 'version': row.version})
    return spec(db, user['tenant_id'], row.code)
