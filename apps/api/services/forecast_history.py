"""Extract bounded saved headlines in SQL, never fetch full scenarios for lists."""
from sqlalchemy import select
from ..forecast_models import ForecastDecision


def present_page(db, user, records):
    if not records: return []
    saved = ForecastDecision.result_snapshot
    inputs = ForecastDecision.input_snapshot
    # JSON scalar operators work in SQLite and PostgreSQL; actual historical
    # snapshots remain in the database until explicitly opening one detail.
    query = select(ForecastDecision.id,
        saved['as_of'].as_string().label('as_of'),
        inputs['sku']['code'].as_string().label('sku_code'),
        inputs['sku']['name'].as_string().label('sku_name'),
        inputs['supplier']['name'].as_string().label('supplier_name'),
        saved['forecast']['daily'].as_string().label('forecast_daily'),
        saved['forecast']['reliable'].as_boolean().label('reliable'),
        saved['forecast']['observed_days'].as_integer().label('observed_days'),
        saved['recommendation']['quantity'].as_integer().label('recommendation_quantity'),
        saved['recommendation']['blocked'].as_boolean().label('recommendation_blocked'),
        saved['recommendation']['reason'].as_string().label('recommendation_reason')).where(
            ForecastDecision.tenant_id == user['tenant_id'], ForecastDecision.id.in_([row.id for row in records]))
    headlines = {row.id: dict(row._mapping) for row in db.execute(query)}
    fields = ('id', 'title', 'sku_id', 'supplier_id', 'status', 'version', 'selected_quantity', 'created_at', 'algorithm_version')
    return [{**{key: getattr(row, key) for key in fields}, **headlines[row.id],
             'source_basis': 'saved_forecast_not_current_source_verification', 'external_writes': False}
            for row in records if row.id in headlines]
