"""Actual PostgreSQL bounded designer projections and exact source composition."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event,update
from sqlalchemy.orm import Session
from apps.api.models import SKU
from apps.api.workspace_models import BrandPreset,DesignAsset,DesignProject
from apps.api.domains import design_reads,paged_lists
from apps.api.security import actor
from test_postgres import postgres  # noqa: F401


def test_postgres_designer_pages_projection_unicode_and_frozen_preset(postgres,monkeypatch):
    at=datetime(2030,1,2,tzinfo=timezone.utc);monkeypatch.setattr(paged_lists,'now',lambda:at)
    with Session(postgres) as db:
        db.add(SKU(id='sku',tenant_id='one',code='ЁЖ100%_',name='Товар',category='food',stock=1,price=Decimal('1'),cost=Decimal('2')))
        db.add(BrandPreset(id='preset',tenant_id='one',name='Бренд',background='#FFFFFF',accent='#123456',text_color='#000000',font='Arial',version=3,created_at=at-timedelta(days=1)))
        db.add(DesignAsset(id='asset',tenant_id='one',sku_id='sku',name='Фото',kind='source',rights='PRIVATE_RIGHTS',data=b'PRIVATE_BYTES',width=600,height=600,sha256='a'*64,creator='PRIVATE_ACTOR',created_at=at-timedelta(days=1)))
        for index in range(27):
            db.add(DesignProject(id=f'project{index:02}',tenant_id='one',sku_id='sku',preset_id='preset',source_asset_id='asset',result_asset_id='asset',
                title='Макет',brief='PRIVATE_BRIEF',settings={'composition':{'headline':'Текст','caption':'','layout':'portrait'},'preset':{'id':'preset','name':'Бренд','background':'#FFFFFF','accent':'#123456','text_color':'#000000','font':'Arial','version':2}},
                status='draft',created_at=at-timedelta(days=1)))
        db.add(DesignProject(id='foreign',tenant_id='two',sku_id='sku',preset_id='preset',source_asset_id='asset',result_asset_id='asset',title='FOREIGN',brief='',settings={},status='draft',created_at=at-timedelta(days=1)))
        db.commit()
    app=FastAPI();app.state.engine=postgres;app.include_router(design_reads.router)
    user={'id':'designer','tenant_id':'one','roles':['designer'],'demo':False};app.dependency_overrides[actor]=lambda:user
    sql=[]
    def record(_conn,_cursor,statement,_parameters,_context,_executemany):sql.append(statement.lower())
    event.listen(postgres,'before_cursor_execute',record)
    try:
        with TestClient(app) as client:
            first=client.get('/design/projects-page',params={'q':'ёж100%_'});assert first.status_code==200,first.text
            data=first.json();assert len(data['items'])==25 and data['has_more']
            second=client.get('/design/projects-page',params={'q':'ёж100%_','cursor':data['next_cursor']})
            assert second.status_code==200 and len(second.json()['items'])==2
            assert client.get('/design/projects-page',params={'q':'ёж100__'}).json()['items']==[]
            for private in ['design_projects.settings','design_projects.brief','design_assets.data','design_assets.rights','skus.price','skus.cost']:
                assert not any(private in statement for statement in sql)
            exact=client.get('/design-read/projects/project00');assert exact.status_code==200,exact.text
            result=exact.json();assert result['settings']['preset']['version']==2 and result['current_preset_version']==3 and result['preset_matches_current_version'] is False
            assert result['history']['available'] is False
            assert client.get('/design-read/projects/foreign').status_code==404
            with Session(postgres) as db:
                db.execute(update(DesignProject).where(DesignProject.id=='project00').values(source_asset_id='missing'));db.commit()
            unavailable=client.get('/design-read/projects/project00').json();assert unavailable['source_asset_id'] is None and not unavailable['parent_links_complete']
    finally:event.remove(postgres,'before_cursor_execute',record)
