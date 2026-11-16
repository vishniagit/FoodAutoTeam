"""Monthly workbook plan alongside actuals; workbook facts never become MP facts."""
from datetime import date
from decimal import Decimal
from sqlalchemy import select
from ..calculation_models import CalculationRecord
from ..unit_sync_models import FFNorm
from .unit_sync import KIND, content_hash
from .expense_scenarios import money


def amount(value):
    return money(value) if value is not None else None


def enrich(db, user, month, sources):
    plans = {}
    for row in db.scalars(select(CalculationRecord).where(CalculationRecord.tenant_id == user['tenant_id'], CalculationRecord.kind == KIND,
        CalculationRecord.snapshot['month'].as_string() == month).order_by(CalculationRecord.created_at, CalculationRecord.id)):
        basis = {k: v for k, v in row.snapshot.items() if k not in ('provider', 'revision')}
        if content_hash(basis) != row.fingerprint: continue
        plans[row.sku_id, row.snapshot['provider']] = row
    norms = {}
    for row in db.scalars(select(FFNorm).where(FFNorm.tenant_id == user['tenant_id'], FFNorm.month == date.fromisoformat(month+'-01'))
        .order_by(FFNorm.created_at, FFNorm.id)):
        norms[row.sku_id] = row
    for item in sources['items']:
        plan = plans.get((item.get('sku_id'), item.get('provider')))
        ff = norms.get(item.get('sku_id'))
        factor = Decimal(str(item['factor'])) if item.get('factor') else None
        # Workbook values are per catalog unit. The existing grid's prices,
        # costs and actual.units are per marketplace offer (already converted
        # by product_economics.sources); scale only the workbook plan/norms.
        values = plan.snapshot['values'] if plan else {}
        raw_price = Decimal(values['price']) if values.get('price') is not None else None
        raw_cost = Decimal(values['unit_cost']) if values.get('unit_cost') is not None else None
        expense = None
        needed = ('commission_total', 'freight', 'fulfillment')
        if plan and all(values.get(k) is not None for k in needed):
            expense = sum((Decimal(values[k]) for k in needed), Decimal(0))
            if not values.get('promotion_in_commission'):
                expense = expense+Decimal(values['promotion']) if values.get('promotion') is not None else None
        raw_profit = raw_price-raw_cost-expense if raw_price is not None and raw_cost is not None and expense is not None else None
        actual = item.get('actual') or {}
        units = Decimal(str(actual['units'])) if actual.get('units') else None
        actual_profit = Decimal(str(actual['profit']))/units if units and units > 0 and actual.get('complete') and actual.get('profit') is not None else None
        item['file_plan'] = {'source_ref': plan.snapshot['source_ref'] if plan else None,
            'price': amount(raw_price*factor) if raw_price is not None and factor else None,
            'unit_cost': amount(raw_cost*factor) if raw_cost is not None and factor else None,
            'profit': amount(raw_profit*factor) if raw_profit is not None and factor else None,
            'values': values, 'reason': None if plan else 'Нет принятого плана файла за выбранный месяц'}
        actual_ff = actual.get('expense_groups', {}).get('fulfillment') if actual.get('complete') and units and units > 0 else None
        file_ff = (ff.actual if ff.actual is not None else ff.normative)*factor if ff and factor and (ff.actual is not None or ff.normative is not None) else None
        ff_per_unit = Decimal(str(actual_ff))/units if actual_ff is not None else file_ff
        item['fulfillment'] = {'per_unit': amount(ff_per_unit),
            'basis': 'system_actual' if actual_ff is not None else 'ff_norms' if ff else None,
            'run_id': ff.run_id if ff and actual_ff is None else None,
            'reason': None if actual_ff is not None or ff else 'Нет затрат ФФ за выбранный месяц'}
        # money_v2's product contribution already deducts marketplace expenses;
        # company fulfillment is otherwise shared, not allocated to this SKU.
        # A file fallback supplies that missing cost, never a second deduction
        # of fulfillment already present in the actual expense groups.
        item['actual_profit_before_ff_per_unit'] = amount(actual_profit)
        comparable = actual_profit
        if actual_ff is None:
            comparable = actual_profit-ff_per_unit if actual_profit is not None and ff_per_unit is not None else None
        item['actual_profit_per_unit'] = amount(comparable)
        item['actual_profit_basis'] = 'system' if actual_ff is not None else 'system_with_file_ff' if comparable is not None else None
        item['actual_minus_plan'] = amount(comparable-raw_profit*factor) if comparable is not None and raw_profit is not None and factor else None
    return sources
