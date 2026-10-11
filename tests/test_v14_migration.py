from datetime import date
from decimal import Decimal
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
from apps.api.forecast_models import ForecastDecision
from apps.api.cost_models import LotCost,LotCostRevision
from apps.api.experiment_models import ContentExperiment


@pytest.mark.parametrize('kind',['forecast','cost','revision','experiment'])
def test_v14_upgrade_roundtrip_and_evidence_guard(tmp_path,kind):
    engine=create_engine('sqlite:///'+str(tmp_path/'v14.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'2101afb52213')
        command.upgrade(cfg,'head');command.downgrade(cfg,'2101afb52213');command.upgrade(cfg,'head')
    factories={
        'forecast':lambda:ForecastDecision(sku_id='sku',title='Scenario',input_snapshot={},result_snapshot={}),
        'cost':lambda:LotCost(receipt_id='receipt',effective_on=date(2026,1,1),base_cost_source='Invoice',charges=[],basis={},calculation={},total_cost=Decimal('1.00'),unit_cost=Decimal('1.00'),creator='person'),
        'revision':lambda:LotCostRevision(cost_id='cost',version=1,actor='person',snapshot={}),
        'experiment':lambda:ContentExperiment(sku_id='sku',channel='WB',title='Comparison',idempotency_key='comparison-1',request_hash='a'*64,period_start=date(2026,1,1),period_end=date(2026,1,2),minimum_impressions=100,variants=[]),
    }
    with Session(engine) as db:
        row=factories[kind]();row.tenant_id='demo';db.add(row);db.commit()
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        with pytest.raises(RuntimeError,match='Cannot downgrade saved v14 records'):
            command.downgrade(cfg,'2101afb52213')
        assert connection.scalar(text('SELECT COUNT(*) FROM '+row.__tablename__))==1
    engine.dispose()
