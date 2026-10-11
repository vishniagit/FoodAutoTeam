"""Malformed upload bodies must reject safely before persistent side effects."""
import csv
import pytest
from sqlalchemy import func,select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit,SKU
from apps.api.workspace_models import DesignAsset,ImportBatch,OutboxEvent
from test_api import client,login


def counts():
    with Session(app.state.engine) as db:
        return tuple(db.scalar(select(func.count()).select_from(model)) for model in (SKU,Audit,DesignAsset,ImportBatch,OutboxEvent))


@pytest.mark.parametrize('encoded',['кириллица','😀','bad!base64'])
def test_malformed_png_base64_is_422_without_storage_or_audit(client,encoded):
    login(client)
    product=client.get('/catalog').json()[0]
    before=counts()
    response=client.post('/design/assets',json={'sku_id':product['id'],'name':'Ошибка изображения','rights':'Тестовые права','png':'data:image/png;base64,'+encoded})
    assert response.status_code==422,response.text
    assert response.json()=={'detail':'Некорректные данные изображения'}
    assert response.headers['cache-control']=='no-store'
    assert counts()==before


def payload(text):
    return {'source_key':'security-invalid-csv','csv_text':text,'mapping':{key:key for key in ('code','name','category','price','cost')},'dry_run':False}


@pytest.mark.parametrize('invalid',[
    'code;name;category;price;cost\nNEW-1;'+('x'*(csv.field_size_limit()+1))+';food;100;50',
    ('x'*(csv.field_size_limit()+1))+';name;category;price;cost\nNEW-1;Name;food;100;50',
    'code;name;category;price;cost\nNEW-1;Valid name;food;100;50\nNEW-2;"unterminated',
],ids=['oversized-field','oversized-header','unterminated-after-valid-prefix'])
def test_csv_parser_failure_is_422_and_valid_prefix_does_not_commit(client,invalid):
    login(client)
    before=counts()
    response=client.post('/catalog-import',json=payload(invalid))
    assert response.status_code==422,response.text
    assert response.json()['detail'].startswith('Некорректный CSV:')
    assert response.headers['cache-control']=='no-store'
    assert counts()==before


def test_valid_quoted_csv_multiline_and_delimiter_still_imports(client):
    login(client)
    response=client.post('/catalog-import',json=payload('code;name;category;price;cost\nSEC-CSV-VALID;"Название; товара\nс продолжением";food;100;50'))
    assert response.status_code==200,response.text
    assert response.json()['created']==1
    with Session(app.state.engine) as db:
        row=db.scalar(select(SKU).where(SKU.tenant_id=='demo',SKU.code=='SEC-CSV-VALID'))
        assert row.name=='Название; товара\nс продолжением'
