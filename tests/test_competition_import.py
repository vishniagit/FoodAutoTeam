"""Competitor import previews, atomic writes, idempotency and source evidence."""
import base64
import csv
import io
from datetime import timedelta
from zipfile import ZipFile
import pytest
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Task,now
from apps.api.competition_models import CompetitionWatch as Watch,CompetitionObservation as Observation
from apps.api.marketplace_work_models import MarketplaceOffer as Offer
from apps.api.security import actor
from apps.api.services.competition_import import COLUMNS
from test_api import client,login
from test_competition import setup,create,observe


def row(**changes):
    return {'own_provider':'wb','own_sku':'A','provider':'ozon','seller':'Конкурент','url':'https://www.ozon.ru/product/123/',
            'region':'Москва','unit':'кг','own_quantity':'0,5','rival_quantity':'0,25','price':'100,00','own_price':'250,00',
            'available':'да','condition':'общедоступная','observed_at':(now()-timedelta(minutes=1)).isoformat(),**changes}


def file(rows):
    stream=io.StringIO();writer=csv.writer(stream,delimiter=';');writer.writerow(COLUMNS.values())
    for value in rows:writer.writerow([value.get(key,'') for key in COLUMNS])
    return {'file_name':'prices.csv','content_base64':base64.b64encode(stream.getvalue().encode('utf-8-sig')).decode(),'timezone':'Europe/Moscow'}


def preview(client,body):
    response=client.post('/competition/imports/preview',json=body)
    assert response.status_code==200,response.text
    return response.json()


def apply(client,body,checked):return client.post('/competition/imports/apply',json={**body,'preview_hash':checked['preview_hash']})


def counts():
    with Session(app.state.engine) as db:return tuple(db.scalar(select(func.count()).select_from(model)) for model in (Watch,Observation))


def test_preview_never_writes_and_same_import_is_repeatable(client,monkeypatch):
    setup(client,monkeypatch);body=file([row()]);checked=preview(client,body)
    assert checked['summary']['ready']==1 and checked['can_apply'] and counts()==(0,0)
    first=apply(client,body,checked);assert first.status_code==201,first.text
    assert first.json()['created']==1 and counts()==(1,1)
    second=apply(client,body,checked);assert second.status_code==201,second.text
    assert second.json()['created']==0 and counts()==(1,1)
    data=client.get('/competition').json();watch=next(r for r in data['items'] if r['provider']=='wb')['watches'][0]
    assert watch['gap_percent']=='25.0' and watch['latest']['source']=='file'
    assert client.get('/competition/watches/'+watch['id']+'/history').json()['items'][0]['source']=='file'


def test_all_three_platforms_and_duplicate_rows_import_once(client,monkeypatch):
    setup(client,monkeypatch);one=row();body=file([one,one,row(own_provider='Ozon'),row(own_provider='Яндекс Маркет')]);checked=preview(client,body)
    assert checked['summary']['ready']==3 and checked['summary']['duplicate']==1
    response=apply(client,body,checked);assert response.status_code==201,response.text
    assert response.json()['created']==3 and counts()==(3,3)


@pytest.mark.parametrize('change',[{'price':'-1'},{'own_quantity':'0'},{'region':''},{'condition':''},{'own_sku':'missing'},
                                  {'observed_at':(now()+timedelta(days=1)).isoformat()},{'url':'https://localhost/private'}])
def test_one_invalid_row_blocks_the_whole_import(client,monkeypatch,change):
    setup(client,monkeypatch);body=file([row(),row(**change)]);checked=preview(client,body)
    assert checked['summary']['error'] and not checked['can_apply']
    assert apply(client,body,checked).status_code==422 and counts()==(0,0)


def test_changed_file_or_mapping_requires_new_preview(client,monkeypatch):
    own=setup(client,monkeypatch);body=file([row()]);checked=preview(client,body)
    assert apply(client,file([row(price='90')]),checked).status_code==409
    with Session(app.state.engine) as db:
        db.get(Offer,own['wb']).version+=1;db.commit()
    assert apply(client,body,checked).status_code==409 and counts()==(0,0)


def test_conflicting_prices_for_same_instant_are_not_arbitrarily_chosen(client,monkeypatch):
    setup(client,monkeypatch);one=row();body=file([one,{**one,'price':'90'}]);checked=preview(client,body)
    assert checked['summary']['error']==1 and 'Противоречивые' in checked['rows'][1]['errors'][0]
    assert apply(client,body,checked).status_code==422


def test_xlsx_is_supported_and_formulas_are_rejected(client,monkeypatch):
    setup(client,monkeypatch)
    from xml.sax.saxutils import escape
    from apps.api.services.calculation_import import column_name
    def xlsx(formula=False):
        out=io.BytesIO();data=row()
        with ZipFile(out,'w') as z:
            z.writestr('xl/workbook.xml','<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Цены" r:id="s1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="s1" Target="worksheets/sheet1.xml"/></Relationships>')
            rows=[]
            for index,values in enumerate([list(COLUMNS.values()),[data.get(key,'') for key in COLUMNS]],1):
                cells=[]
                for col,value in enumerate(values):
                    ref=column_name(col)+str(index)
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is>'+('<f>1+1</f>' if formula and index==2 and col==10 else '')+'</c>')
                rows.append(f'<row r="{index}">'+''.join(cells)+'</row>')
            z.writestr('xl/worksheets/sheet1.xml','<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join(rows)+'</sheetData></worksheet>')
        return {'file_name':'prices.xlsx','content_base64':base64.b64encode(out.getvalue()).decode(),'timezone':'Europe/Moscow'}
    checked=preview(client,xlsx());assert checked['summary']['ready']==1
    assert preview(client,xlsx(True))['summary']['error']==1


def test_template_is_tenant_scoped_and_blank_rows_are_not_fabricated_observations(client,monkeypatch):
    own=setup(client,monkeypatch);template=client.get('/competition/import-template',params={'offer_id':own['ym']})
    assert template.status_code==200
    values=list(csv.DictReader(io.StringIO(template.text.lstrip('\ufeff')),delimiter=';'))
    assert len(values)==1 and values[0][COLUMNS['own_provider']]=='ym'
    body={'file_name':'template.csv','content_base64':base64.b64encode(template.content).decode()}
    assert client.post('/competition/imports/preview',json=body).status_code==422
    login(client,'viewer');assert client.post('/competition/imports/preview',json=file([row()])).status_code==403
    app.dependency_overrides[actor]=lambda:{'id':'other','roles':['head'],'tenant_id':'other'}
    assert client.get('/competition/import-template',params={'offer_id':own['ym']}).status_code==404
    assert preview(client,file([row()]))['summary']['error']==1


def test_import_rejects_disabled_watch_and_manual_source_forgery(client,monkeypatch):
    own=setup(client,monkeypatch);watch=create(client,own['wb'],provider='ozon',seller='Конкурент',url='https://www.ozon.ru/product/123/').json()['id']
    assert client.patch('/competition/watches/'+watch,json={'version':1,'enabled':False}).status_code==200
    assert preview(client,file([row()]))['summary']['error']==1
    assert observe(client,watch,request_key='import:forged-key').status_code==422


def test_late_database_conflict_rolls_back_all_new_rows(client,monkeypatch):
    from sqlalchemy.exc import IntegrityError
    from apps.api.services import competition
    setup(client,monkeypatch);body=file([row(),row(own_provider='ozon')]);checked=preview(client,body)
    original=competition.observe;calls=[]
    def failing(*args):
        calls.append(1)
        if len(calls)==2:raise IntegrityError('synthetic conflict',{},Exception('fixture'))
        return original(*args)
    monkeypatch.setattr(competition,'observe',failing)
    assert apply(client,body,checked).status_code==409 and counts()==(0,0)


def test_import_preserves_old_check_time_and_does_not_make_it_fresh(client,monkeypatch):
    setup(client,monkeypatch);body=file([row(observed_at='01.01.2020 12:30')]);checked=preview(client,body)
    assert apply(client,body,checked).status_code==201
    record=next(r for r in client.get('/competition').json()['items'] if r['provider']=='wb')
    assert not record['watches'][0]['fresh'] and record['watches'][0]['latest']['observed_at'].startswith('2020-01-01T09:30')
    assert 'observation_due' in [s['code'] for s in record['signals']]


def test_signals_are_comparable_and_review_tasks_do_not_duplicate(client,monkeypatch):
    own=setup(client,monkeypatch);watch=create(client,own['wb']).json()['id'];observe(client,watch)
    data=client.get('/competition').json();record=next(r for r in data['items'] if r['provider']=='wb')
    assert 'competitor_cheaper' in [s['code'] for s in record['signals']]
    path='/competition/offers/'+own['wb']+'/review-task';one=client.post(path);two=client.post(path)
    assert one.status_code==201,one.text
    assert one.json()['task_id']==two.json()['task_id']
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(Task).where(Task.source=='competition_review'))==1
    login(client,'viewer');assert client.post(path).status_code==403
