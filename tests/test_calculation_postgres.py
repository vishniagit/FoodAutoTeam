"""Native migration/locking checks in an owned PostgreSQL test schema."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import text, select
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.models import SKU
from apps.api.calculation_models import ProductCostVersion
from apps.api.calculation_schemas import CalculationCostInput
from apps.api.services.calculation_center import save_cost


def test_postgres_cost_locking_money_and_immutable_evidence(postgres):
    user = {'id': 'test', 'roles': ['head'], 'tenant_id': 'one'}
    with Session(postgres) as db:
        sku = SKU(tenant_id='one', code='C-1', name='Товар', category='Тест', stock=0, cost=Decimal(0), price=Decimal(0), channels=[], status='active')
        db.add(sku); db.commit(); identity = sku.id
    def write(_):
        body = CalculationCostInput.model_validate({'expected_version': 0, 'effective_on': '2026-01-01', 'state': 'confirmed', 'unit': 'набор',
            'source_ref': 'Счёт 118', 'request_key': str(uuid4()), 'lines': [{'label': 'Плёнка', 'kind': 'packaging', 'quantity': '0.008', 'unit_price': '4990', 'unit': 'рулон', 'source_ref': 'Норма на этикетку'}]})
        with Session(postgres) as db:
            try:
                result = save_cost(db, user, identity, body); db.commit(); return result['unit_cost']
            except HTTPException as exc:
                db.rollback(); return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(write, range(2)))
    assert sorted(map(str, results)) == ['39.920000', '409']
    with Session(postgres) as db: assert len(db.scalars(select(ProductCostVersion)).all()) == 1
    with pytest.raises(Exception, match='append-only'):
        with postgres.begin() as connection: connection.execute(text('DELETE FROM product_cost_versions'))


def test_postgres_scenario_revision_conflicts_do_not_lose_saved_inputs(postgres):
    from datetime import date
    from sqlalchemy.exc import IntegrityError
    from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
    from apps.api.calculation_models import CalculationRecord
    from apps.api.services import product_economics as service
    user = {'id':'test', 'roles':['head'], 'tenant_id':'one'}
    with Session(postgres) as db:
        sku = SKU(tenant_id='one',code='ECO-1',name='Товар',category='Тест',stock=0,cost=Decimal(100),price=Decimal(0),channels=[],status='active')
        account = MarketplaceAccount(tenant_id='one',provider='wb',account_key='test',label='Тестовый кабинет',secret_ref='synthetic')
        db.add_all([sku,account]);db.flush()
        offer = MarketplaceOffer(tenant_id='one',account_id=account.id,external_sku='123',sku_id=sku.id,unit_factor=1,confirmed_by='test')
        db.add(offer);db.commit();identity=offer.id
    month=str(date.today())[:7]
    inputs=service.ScenarioInput.model_validate({'name':'Исходный','month':month,'items':[{'offer_id':identity,'units':30,
        'conditions':[{'effective_on':month+'-01','price':'1000','unit_cost':'100','expenses':{'percent':'10','per_unit':'80','source_ref':'Подтверждённый сценарий'}}]}]})
    with Session(postgres) as db:
        calculated=service.preview(db,user,inputs)
        saved=service.save(db,user,service.ScenarioSave(inputs=inputs,preview_hash=calculated['preview_hash'],request_key=uuid4()));db.commit()
    def edit(index):
        updated=inputs.model_copy(update={'name':'Вариант '+str(index)})
        with Session(postgres) as db:
            result=service.preview(db,user,updated)
            try:
                value=service.save(db,user,service.ScenarioSave(inputs=updated,scenario_id=saved['snapshot']['scenario_id'],
                    expected_revision_id=saved['id'],preview_hash=result['preview_hash'],request_key=uuid4()))
                db.commit();return value['snapshot']['revision']
            except (HTTPException,IntegrityError):
                db.rollback();return 409
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(edit,range(2)))
    assert sorted(results)==[2,409]
    with Session(postgres) as db:
        rows=list(db.scalars(select(CalculationRecord).where(CalculationRecord.kind==service.KIND)))
        assert len(rows)==2
        assert service.latest(db,'one',saved['snapshot']['scenario_id']).snapshot['revision']==2
        assert service.revision(db,user,saved['id']).snapshot['inputs']['name']=='Исходный'
