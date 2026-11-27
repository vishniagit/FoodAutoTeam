"""ST regression contract captured on MX2 using synthetic data."""
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi.encoders import jsonable_encoder
import json
from sqlalchemy.orm import Session

from apps.api.services import (
    abc_v2, calc_settings, channels_v2, funnel_v2, morning_v2, ozon_fees_v2, price_effect_v2,
    review_insights_v2, sku_lifecycle, stuck_v2, task_rules_v2, trends_v2,
    wb_stock_v2, workspace_signals,
)
from apps.api.workspace_v2_models import WorkspaceSignalRule
from test_platform_api_core import engine, populated, user  # noqa: F401

FIXTURE = Path(__file__).parent / 'fixtures' / 'calc_settings_st_golden.json'


def test_mx2_calculation_bytes(engine, populated, monkeypatch):
    today = date(2026, 11, 14)
    instant = datetime(2026, 11, 14, 12, tzinfo=timezone.utc)
    for module in (trends_v2, channels_v2, ozon_fees_v2, price_effect_v2, abc_v2, wb_stock_v2, review_insights_v2):
        for name in ('moscow_today', 'today'):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda: today)
    for module in (task_rules_v2, morning_v2, sku_lifecycle):
        if hasattr(module, 'now'):
            monkeypatch.setattr(module, 'now', lambda: instant)
    monkeypatch.setattr(sku_lifecycle, 'today', lambda: today)
    with Session(engine) as db:
        person = user()
        calc_settings.update(db, person, 0, {'sync.settle_days': 0})
        result = {
            'trends': trends_v2.report(db, person),
            'signals': dict(zip(('active', 'known'), workspace_signals.candidates(db, WorkspaceSignalRule(
                tenant_id='pa1', code='S3', config=workspace_signals.CATALOG['S3']['config']), instant))),
            'wb_stock': wb_stock_v2.report(db, person),
            'stuck': stuck_v2.report(db, person),
            'channels': channels_v2.report(db, person),
            'price_effect': price_effect_v2.report(db, person, until=today),
            'fees': ozon_fees_v2.report(db, person),
            'funnel': funnel_v2.overview(db, person),
            'reviews': review_insights_v2.overview(db, person, days=3650),
            'task_rules': task_rules_v2.report(db, person),
            'abc': abc_v2.report(db, person, 28),
            'morning': morning_v2.tasks(db, person, 'marketplace_manager', instant),
            'candidates': sku_lifecycle.candidates(db, 'pa1'),
        }
        result['signals']['known'] = sorted(result['signals']['known'])
    payload = (json.dumps(jsonable_encoder(result), ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()
    assert payload == FIXTURE.read_bytes()
