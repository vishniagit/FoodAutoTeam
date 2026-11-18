"""Actual additive v48 index migration and native bounded projection proof."""
import os
from datetime import datetime,timezone
from decimal import Decimal
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine,inspect,text,event
from sqlalchemy.orm import Session
from tests.historical_operating_schema import historical_table
from apps.api.models import SKU
from apps.api.workspace_models import Review,ContentCard,Idea
from apps.api.services import growth_reads as service

HEAD='c948cb7e3920'
PARENT='c947ab6e2810'
TABLES=('reviews','content_cards','ideas')

@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None;schema=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL not configured')
        schema='growth_migration_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'growth.db'))
    config=Config('alembic.ini')
    try:
        with engine.begin() as connection:config.attributes['connection']=connection;command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('growth_migration_') and len(schema)==len('growth_migration_')+32
            with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()

def test_actual_indexes_empty_roundtrip(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        for table in TABLES:
            indices={i['name']:i['column_names'] for i in inspect(connection).get_indexes(table)}
            assert indices['ix_'+table+'_tenant_created_id']==['tenant_id','created_at','id']
        config.attributes['connection']=connection;command.downgrade(config,PARENT)
        for table in TABLES:assert 'ix_'+table+'_tenant_created_id' not in {i['name'] for i in inspect(connection).get_indexes(table)}
        command.upgrade(config,HEAD)
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD

def test_actual_reads_private_projection_decimal_and_populated_index_roundtrip(migrated):
    engine,config=migrated;at=datetime.now(timezone.utc);user={'id':'head','tenant_id':'one','roles':['head']}
    with Session(engine) as db:
        db.execute(historical_table(db.connection(), SKU).insert().values(id='sku',tenant_id='one',code='Code',name='Name',category='other',stock=1,price=100,cost=77))
        for tenant in ('one','other'):
            for index in range(27):
                common={'id':tenant+str(index),'tenant_id':tenant,'created_at':at,'updated_at':at,'version':1}
                db.add(Review(sku_id='sku',channel='WB',source_id=tenant+str(index),text='Public text',rating=5,status='draft',safety_flag=False,draft='PRIVATE_DRAFT',**common))
                db.add(ContentCard(sku_id='sku',channel='WB',title='Title',description='PRIVATE_DESCRIPTION',facts={'declared':'fact'},status='draft',**common))
                # Pinned revision: ideas without the IR23 columns (category, audience).
                db.execute(historical_table(db.connection(), Idea).insert().values(title='Idea',concept='PRIVATE_CONCEPT',price=Decimal('100.01'),cost=Decimal('20.02'),fees_pct=Decimal('30.00'),min_margin_pct=Decimal('20.00'),components={k:'0.5' for k in service.WEIGHTS},status='draft',reason='',**common))
        db.commit()
    statements=[]
    def observe(_c,_cu,s,_p,_ctx,_m):statements.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:
        with Session(engine) as db:
            filters={'status':None,'channel':None,'sku_id':None,'q':None}
            for kind in service.KINDS:
                first=service.paged(db,user,kind,filters,25,None);second=service.paged(db,user,kind,filters,25,first['next_cursor'])
                assert len(first['items'])==25 and len(second['items'])==2 and not second['has_more']
                assert all(item['id'].startswith('one') for item in first['items'])
                assert service.summary(db,user,kind,filters)['total']==27
            page_sql=' '.join(statements).lower()
            assert all(field not in page_sql for field in ('reviews.draft','content_cards.facts','content_cards.description','ideas.cost','ideas.concept','ideas.components','skus.cost'))
            assert service.exact(db,user,'ideas','one0')['price']=='100.01'
            assert service.exact(db,user,'ideas','one0')['economics'] is not None
            with pytest.raises(Exception) as error:service.exact(db,user,'ideas','other0')
            assert error.value.status_code==404
            db.rollback()
    finally:event.remove(engine,'before_cursor_execute',observe)
    with engine.begin() as connection:
        config.attributes['connection']=connection;command.downgrade(config,PARENT);command.upgrade(config,HEAD)
        for table in TABLES:assert connection.scalar(text(f'SELECT COUNT(*) FROM {table}'))==54
