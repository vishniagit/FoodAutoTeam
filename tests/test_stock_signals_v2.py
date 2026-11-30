"""Stock by region, sales signals and actual prices of the new workspace."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.models import now, Task
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceFact as Fact,MarketplaceJob as Job,MarketplaceAccount as Account
from apps.api.services.assortment import import_assortment

money=lambda value:{'amount':str(value),'currency':'RUB'}


def seed(stock,sales):
    a,b,o1,o2=sources();today=moscow_today()
    with Session(app.state.engine) as db:
        import_assortment(db,'demo');db.flush()
        for o in db.scalars(select(Offer).where(Offer.id.in_([o1,o2]))):o.unit_factor=1
        sku=db.scalar(select(Offer).where(Offer.id==o1)).sku_id
        accounts={'wb':a,'ozon':b};jobs={}
        for provider,account in accounts.items():
            job=Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind='sales',since=today-timedelta(days=40),until=today,status='done',next_attempt_at=now());db.add(job);db.flush();jobs[provider]=job.id
        for i,(warehouse,cluster,grade,quantity) in enumerate(stock):
            db.add(Fact(tenant_id='demo',account_id=b,kind='stocks',source_id=f'st{i}',external_sku='456',day=today,category='available_stock_count',amount=None,quantity=quantity,warehouse=warehouse,
                        raw={'cluster_name':cluster,'turnover_grade_cluster':grade,'ads':50},payload_hash='0'*64,job_id=jobs['ozon']))
        for i,(provider,days,quantity,raw) in enumerate(sales):
            db.add(Fact(tenant_id='demo',account_id=accounts[provider],kind='sales',source_id=f'sa{i}',external_sku='123' if provider=='wb' else '456',day=today-timedelta(days=days),
                        category='sale',amount=Decimal(1000),quantity=quantity,raw=raw,payload_hash='0'*64,job_id=jobs[provider]))
        db.commit()
    return sku


def test_settings_overview_lists_streams_rules_and_owner_items(client):
    from apps.api.marketplace_work_models import MarketplaceStream as Stream
    sku=seed([],[('wb',2,1,{})])
    with Session(app.state.engine) as db:
        wb=db.scalar(select(Account.id).where(Account.provider=='wb'))
        db.add(Stream(tenant_id='demo',account_id=wb,kind='stocks',interval_minutes=60,enabled=True,error='Ключ отклонён или не имеет права на чтение отчёта.'))
        db.add(Stream(tenant_id='demo',account_id=wb,kind='sales',interval_minutes=60,enabled=True,last_success_at=now()))
        db.add(Task(tenant_id='demo',source='v2.s3',object_ref=sku,title='t',role='marketplace_manager',priority='high',due_at=now()))
        db.commit()
    login(client);data=client.get('/v2/settings/overview').json()
    states={(s['provider'],s['kind']):s['state'] for s in data['streams']}
    assert states[('wb','stocks')]=='error' and states[('wb','sales')]=='ok' and data['streams'][0]['kind']=='stocks'
    keys=[o['key'] for o in data['owner']]
    assert keys[0]=='wb_token' and 'cost' in keys and 'people' in keys and data['rules'] and len(data["rules"])==13
