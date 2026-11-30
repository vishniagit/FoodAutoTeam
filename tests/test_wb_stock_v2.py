"""Stock in WB warehouses against where WB sales ship from; rule S18."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from test_stuck_funnel_v2 import job
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceFact as Fact,MarketplaceStream as Stream

OWN={'warehouseType':'Склад продавца'}


def seed(fresh=True):
    """Card 123: 100 in WB warehouses, sold only from the seller's (2 a day). Card 124: nothing in WB, 1 a day from the seller's."""
    from apps.api.services.assortment import import_assortment
    a,b,o1,o2=sources();today=moscow_today()
    with Session(app.state.engine) as db:
        db.add(Offer(tenant_id='demo',account_id=a,external_sku='124',article='120101',name='Товар Б',barcodes=['4600000000017']))
        db.flush();import_assortment(db,'demo');db.flush()
        ids={o.external_sku:o.sku_id for o in db.scalars(select(Offer).where(Offer.account_id==a))}
        stocks,sales=job(db,a,'stocks'),job(db,a,'sales')
        raw={'warehouseId':'wb','report':{'availability':'nonLiquid'}}
        for i,(external,category,quantity) in enumerate((('123','quantity',100),('123','inWayFromClient',4),('123','inWayToClient',3),('124','quantity',0))):
            db.add(Fact(tenant_id='demo',account_id=a,kind='stocks',source_id=f'w{i}',external_sku=external,day=today,category=category,amount=None,quantity=quantity,warehouse='Склады WB',raw=raw,payload_hash='0'*64,job_id=stocks))
        n=0
        for d in range(1,29):
            for external,units in (('123',2),('124',1)):
                for _ in range(units):
                    n+=1;db.add(Fact(tenant_id='demo',account_id=a,kind='sales',source_id=f's{n}',external_sku=external,day=today-timedelta(days=d),category='sale',amount=Decimal(500),quantity=1,raw=OWN,payload_hash='0'*64,job_id=sales))
        db.add(Stream(tenant_id='demo',account_id=a,kind='stocks',enabled=True,interval_minutes=60,last_success_at=now() if fresh else now()-timedelta(days=3)))
        db.commit()
    return ids


def s18():
    from apps.api.services.workspace_signals import candidates
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    with Session(app.state.engine) as db:
        return candidates(db,Rule(tenant_id='demo',code='S18',mode='active',config={}),now())


def test_rule_s18_one_task_for_all_stuck_cards(client):
    seed()
    active,known=s18()
    assert known=={'wb-stock'} and active['wb-stock'].startswith('Разобрать запас на складах WB: 1 карт., 100 шт. лежат')


def test_rule_s18_waits_for_fresh_stock(client):
    seed(fresh=False)
    assert s18()==({},set())
