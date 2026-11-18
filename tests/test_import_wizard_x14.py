"""X14 synthetic workbooks and isolated SQLite; all model calls are mocked."""
import base64
import io
import json
from datetime import date
from decimal import Decimal
from uuid import uuid4
import pytest
import socket
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client
from test_platform_roles_e13 import identity
from apps.api.models import SKU, Audit
from apps.api.import_models import ImportMappingContext
from apps.api.services import import_wizard as w, import_mapping as ai
from apps.api.domains.platform_v3.import_schemas import ImportMapping, ImportNormalize, ColumnTransform


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*a, **kw): raise AssertionError('X14 tests forbid network calls')
    monkeypatch.setattr(socket.socket, 'connect', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)


def csv_file(text, target='costs', **extra):
    return dict(filename='synthetic.csv',content=base64.b64encode(text.encode('utf-8' if '₽' in text else 'cp1251')).decode(),target=target,**extra)


@pytest.fixture
def admin(client):
    identity(client)
    with Session(client.app.state.engine) as db:
        db.add(SKU(id='x14-sku',tenant_id='e13-fixture',code='X14-001',name='Тестовый товар',category='Продукты',brand='Бренд',price=200,cost=10,stock=1,channels=[]))
        db.commit()
    return client


def mapped(client, body):
    response=client.post('/v3/imports/inspect',json=body)
    assert response.status_code == 200,response.text
    inspected=response.json()
    return dict(body,columns=inspected['mapping'],sheet=inspected['sheet'],header_row=inspected['header_row'])


@pytest.mark.parametrize('target,text',[
    ('costs','Артикул;Себестоимость тыс ₽\nX14-001;1,25'),
    ('products','Артикул;Название;Категория;Цена;Себестоимость\nX14-002;Новинка;Продукты;150;20'),
    ('cash','Дата;Сумма;Статья\n01.10.2026;1250,50;Аренда'),
    ('warehouse','Артикул;Склад;Наименование;Остаток\nX14-001;Основной склад;Тест;10'),
    ('tables','Название;Сумма\nТовар;1,5'),
])
def test_each_target_uses_existing_preview(admin,target,text):
    body=mapped(admin,csv_file(text,target))
    if target == 'warehouse': body['as_of']=str(date.today())
    result=admin.post('/v3/imports/preview',json=body)
    assert result.status_code == 200,result.text
    data=result.json()
    assert data['can_apply'],data
    assert data['preview'] and data['rows']
    if target == 'costs': assert Decimal(data['preview']['items'][0]['amount']) == 1250


def test_merged_xlsx_header_and_errors_are_exportable(admin):
    book=Workbook(); sheet=book.active
    sheet.merge_cells('A1:B1');sheet['A1']='Отчёт владельца'
    sheet.append(['Артикул','Себестоимость']);sheet.append(['X14-001','не число'])
    stream=io.BytesIO();book.save(stream);book.close()
    body=mapped(admin,dict(filename='merged.xlsx',content=base64.b64encode(stream.getvalue()).decode(),target='costs'))
    assert body['header_row'] == 2
    result=admin.post('/v3/imports/preview',json=body).json()
    assert not result['can_apply'] and result['errors']
    exported=admin.post('/v3/imports/errors',json=body)
    assert exported.status_code == 200 and base64.b64decode(exported.json()['content_base64']).startswith(b'PK')


def test_missing_required_duplicate_and_unknown_field(admin):
    body=mapped(admin,csv_file('Артикул;Себестоимость\nX14-001;10'))
    for columns in [[body['columns'][0]], [dict(x,field='sku') for x in body['columns']], [dict(x,field='foreign') for x in body['columns']]]:
        response=admin.post('/v3/imports/preview',json=dict(body,columns=columns))
        assert response.status_code == 422,response.text


def test_target_rights_and_foreign_tenant(admin):
    body=mapped(admin,csv_file('Артикул;Себестоимость\nX14-001;10'))
    identity(admin,'designer')
    assert admin.post('/v3/imports/preview',json=body).status_code == 403
    identity(admin,'admin',tenant='foreign')
    response=admin.post('/v3/imports/preview',json=body)
    assert response.status_code == 200 and not response.json()['can_apply']
    assert response.json()['preview']['items'][0]['error'] == 'SKU не найден'


def test_template_matching_cas_archive_and_tenant(admin):
    body=csv_file('Артикул;Себестоимость\nX14-001;10')
    template={'target':'costs','name':'Мой шаблон','header_signature':['Артикул','Себестоимость'],
              'mapping':{'артикул':'sku','себестоимость':'cost'},'transforms':{}}
    result=admin.post('/v3/imports/templates',json=template)
    assert result.status_code == 201,result.text
    row=result.json()
    assert admin.post('/v3/imports/inspect',json=body).json()['template'] == 'Мой шаблон'
    path='/v3/imports/templates/'+row['id']
    assert admin.patch(path,json={'version':1,'name':'Новое имя'}).status_code == 200
    assert admin.patch(path,json={'version':1,'archived':True}).status_code == 409
    assert admin.patch(path,json={'version':2,'archived':True}).status_code == 200
    assert w.match_template([dict(row,header_signature=['a','b','c','d','e'])],['a','b','c','d'])
    assert not w.match_template([dict(row,header_signature=['a','b','c','d','e'])],['a','b','c'])
    identity(admin,'admin',tenant='foreign')
    assert admin.patch(path,json={'version':3,'name':'Чужой'}).status_code == 404


def test_ai_masked_facts_and_rejected_mapping(admin):
    body=ImportNormalize(**csv_file('Артикул;Себестоимость;ФИО;Телефон;Почта;Оклад;Колонка\nX14-001;10;Иванов Иван Иванович;+79991234567;private@example.test;99999;secret@example.test'),columns=[])
    facts=ai.facts(body)
    raw=json.dumps(facts,ensure_ascii=False)
    for forbidden in ('Иванов Иван','79991234567','private@example','99999','secret@example'): assert forbidden not in raw
    assert all(c['samples'] == [] for c in facts['headers'][2:])
    output=ImportMapping(columns=[{'column':'A','field':'not_a_field'}, {'column':'B','field':'sku'}, {'column':'C','field':'sku'}])
    checked=ai.validate_output(facts,output)
    assert [c.field for c in checked.columns] == [None,'sku',None]
    facts['headers'][1]['samples']=['10','20','bad','wrong','30']
    output=ImportMapping(columns=[{'column':'B','field':'cost'}])
    assert ai.validate_output(facts,output).columns[0].field is None
    with pytest.raises(ValueError): ColumnTransform(multiplier=37)


def test_dictionary_merge_preview_cas_archive_audit_and_permissions(admin):
    path='/v3/dictionaries/categories'
    new=admin.post(path,json={'name':'Другая категория'})
    assert new.status_code == 201,new.text
    dst=new.json()
    rows=admin.get(path).json()['items']; src=next(x for x in rows if x['key']=='Продукты')
    route=path+'/'+src['id']
    body={'destination':dst['id']}
    assert admin.post(route+'/merge',json=body).status_code == 409
    preview=admin.post(route+'/merge-preview',json=body)
    assert preview.status_code == 200,preview.text
    assert preview.json()['count'] == 1
    result=admin.post(route+'/merge',json=dict(body,preview_hash=preview.json()['preview_hash']))
    assert result.status_code == 200,result.text
    with Session(admin.app.state.engine) as db:
        assert db.get(SKU,'x14-sku').category == dst['key']
        assert db.scalar(select(Audit).where(Audit.action=='dictionary.merged'))
    assert next(x for x in admin.get(path).json()['items'] if x['id']==src['id'])['archived']
    identity(admin,'designer')
    assert admin.post(path,json={'name':'Запрещено'}).status_code == 403
    identity(admin,'admin',tenant='foreign')
    assert admin.patch(route,json={'version':1,'name':'Чужое'}).status_code == 404


def test_new_dictionary_value_resolution(admin):
    body=mapped(admin,csv_file('Артикул;Название;Категория;Цена;Себестоимость\nX14-002;Новинка;Новая;150;20','products'))
    data=admin.post('/v3/imports/preview',json=body).json()
    assert not data['can_apply'] and data['dictionary_values'][0]['value']=='Новая'
    data=admin.post('/v3/imports/preview',json=dict(body,resolutions={'categories':{'Новая':'Продукты'}})).json()
    assert data['can_apply'],data


def test_cash_custom_article_and_merge_preserve_core_audit(admin):
    from apps.api.opex_models import OpexEntry, CashCategory
    path='/v3/dictionaries/cash'
    a=admin.post(path,json={'name':'Свой расход'}); b=admin.post(path,json={'name':'Общий расход'})
    assert a.status_code == b.status_code == 201,(a.text,b.text)
    src,dst=a.json(),b.json()
    body=mapped(admin,csv_file('Дата;Сумма;Статья\n01.10.2026;125,50;'+src['key'],'cash'))
    preview=admin.post('/v3/imports/preview',json=body)
    assert preview.status_code == 200,preview.text
    data=preview.json()
    assert data['can_apply'],data
    route='/v3/finance/imports/'+data['preview']['id']+'/apply'
    applied=admin.post(route,json={'version':data['preview']['version']})
    assert applied.status_code == 200,applied.text
    route=path+'/'+src['id']
    impact=admin.post(route+'/merge-preview',json={'destination':dst['id']})
    assert impact.status_code == 200,impact.text
    assert impact.json()['count']==1
    merged=admin.post(route+'/merge',json={'destination':dst['id'],'preview_hash':impact.json()['preview_hash']})
    assert merged.status_code == 200,merged.text
    with Session(admin.app.state.engine) as db:
        entry=db.scalar(select(OpexEntry).where(OpexEntry.tenant_id=='e13-fixture'))
        assert entry.category_code == dst['key'] and entry.amount == Decimal('125.50')
        assert not db.scalar(select(CashCategory).where(CashCategory.code==src['key'])).active
        assert db.scalar(select(Audit).where(Audit.action=='dictionary.merged'))
    builtin=next(x for x in admin.get(path).json()['items'] if x['key']=='rent')
    renamed=admin.patch(path+'/'+builtin['id'],json={'version':builtin['version'],'name':'Новая подпись аренды'})
    assert renamed.status_code == 200,renamed.text
    assert admin.patch(path+'/'+builtin['id'],json={'version':renamed.json()['version'],'archived':True}).status_code == 422


def test_dictionary_stale_merge_and_rename_version(admin):
    path='/v3/dictionaries/categories'
    src=next(x for x in admin.get(path).json()['items'] if x['key']=='Продукты')
    dst=admin.post(path,json={'name':'Целевая'}).json()
    impact=admin.post(path+'/'+src['id']+'/merge-preview',json={'destination':dst['id']}).json()
    with Session(admin.app.state.engine) as db:
        sku=db.get(SKU,'x14-sku');sku.version+=1;db.commit()
    assert admin.post(path+'/'+src['id']+'/merge',json={'destination':dst['id'],'preview_hash':impact['preview_hash']}).status_code == 409
    edited=admin.patch(path+'/'+src['id'],json={'version':src['version'],'name':'Переименовано','position':2})
    assert edited.status_code == 200,edited.text
    assert admin.patch(path+'/'+src['id'],json={'version':src['version'],'archived':True}).status_code == 409


def test_ai_full_runner_is_personal_target_authorized_and_idempotent(admin):
    import asyncio
    from sqlalchemy.orm import sessionmaker
    from apps.api.ai_models import AIRouteConfig
    from apps.api.services import ai_jobs
    from apps.api.services.ai_gateway import ProviderResult
    class Mock:
        name='local_fixture';region='local'
        async def invoke(self,request,model):
            assert 'superprivate@example' not in request.input_text
            return ProviderResult(payload={'columns':[{'column':'B','field':'amount','confidence':.95,'why':'Число'}]},cost=0)
    with Session(admin.app.state.engine) as db:
        db.add(AIRouteConfig(tenant_id='e13-fixture',task_code='import_mapping',data_class='internal',provider='local_fixture',region='local',enabled=True))
        db.commit()
    body=mapped(admin,csv_file('Дата;Неизвестная сумма;Статья;E-mail\n01.10.2026;125,50;Аренда;superprivate@example.test','cash'))
    body['idempotency_key']='x14-mapping-key'
    response=admin.post('/v3/imports/mapping',json=body)
    assert response.status_code == 202,response.text
    job=response.json()
    assert admin.post('/v3/imports/mapping',json=body).json()['id']==job['id']
    sessions=sessionmaker(bind=admin.app.state.engine)
    asyncio.run(ai_jobs.run(sessions,{'local_fixture':Mock()},job['id']))
    result=admin.get('/v3/imports/mapping/'+job['id'])
    assert result.status_code == 200,result.text
    assert result.json()['status']=='done',result.text
    with Session(admin.app.state.engine) as db:
        context=db.scalar(select(ImportMappingContext))
        assert 'superprivate@example' not in json.dumps(context.facts)
    identity(admin,'admin','different-admin')
    assert admin.get('/v3/imports/mapping/'+job['id']).status_code==404
    identity(admin,'designer')
    assert admin.post('/v3/imports/mapping',json=dict(body,idempotency_key='forbidden-target')).status_code==403


def test_migration_up_down_and_model_agreement(tmp_path):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.autogenerate import compare_metadata
    from sqlalchemy import create_engine, MetaData
    from apps.api.models import Base
    path=Path('apps/api/migrations/versions/x14a1b2c3d4e_import_metadata.py')
    spec=importlib.util.spec_from_file_location('x14migration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    assert module.down_revision=='e13a1b2c3d4e'
    engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    metadata=MetaData()
    for name in ('import_templates','import_mapping_contexts','dictionary_entries'): Base.metadata.tables[name].to_metadata(metadata)
    with engine.begin() as connection:
        context=MigrationContext.configure(connection,opts={'compare_type':True})
        with Operations.context(context): module.upgrade()
        assert compare_metadata(context,metadata)==[]
        with Operations.context(context): module.downgrade()
        from sqlalchemy import inspect
        assert inspect(connection).get_table_names()==[]
    engine.dispose()


def test_reader_encoding_delimiter_formulas_and_empty_file(admin):
    body=csv_file('Артикул;Себестоимость\nX14-001;10,25')
    inspected=admin.post('/v3/imports/inspect',json=body).json()
    assert inspected['encoding']=='cp1251' and inspected['delimiter']==';'
    assert inspected['columns'][1]['samples']==['10,25']
    assert admin.post('/v3/imports/inspect',json=dict(body,content=base64.b64encode(b'').decode())).status_code==422
    book=Workbook();sheet=book.active;sheet.append(['Артикул','Себестоимость']);sheet.append(['X14-001','=1+2'])
    stream=io.BytesIO();book.save(stream);book.close()
    body=mapped(admin,dict(filename='formula.xlsx',content=base64.b64encode(stream.getvalue()).decode(),target='costs'))
    review=admin.post('/v3/imports/preview',json=body).json()
    assert not review['can_apply'] and 'Формула' in review['errors'][0]['reason']
    with Session(admin.app.state.engine) as db: assert db.get(SKU,'x14-sku').cost==10


def test_four_of_five_transformed_values_and_masked_truncated_tail():
    values={'fields':w.fields('costs'),'headers':[{'column':'A','samples':['1,2','2','3','4','bad'],'masked':False}]}
    output=ImportMapping(columns=[{'column':'A','field':'cost','transform':{'multiplier':1000}}])
    assert ai.validate_output(values,output).columns[0].field=='cost'
    body=ImportNormalize(**csv_file('Артикул;Себестоимость;Колонка\nX14-001;10;'+('a'*81)+' private@example.test'),columns=[])
    assert ai.facts(body)['headers'][2]['samples']==[]


@pytest.mark.parametrize('method,path,body',[
    ('get','/v3/imports/catalog',None),('get','/v3/imports/templates',None),
    ('get','/v3/imports/mapping/foreign',None),('get','/v3/dictionaries/cash',None),
    ('post','/v3/imports/inspect',{}),('post','/v3/imports/preview',{}),('post','/v3/imports/errors',{}),
    ('post','/v3/imports/mapping',{}),('post','/v3/imports/templates',{}),
    ('patch','/v3/imports/templates/foreign',{}),('post','/v3/dictionaries/categories',{}),
    ('patch','/v3/dictionaries/categories/foreign',{}),
    ('post','/v3/dictionaries/categories/foreign/merge-preview',{}),
    ('post','/v3/dictionaries/categories/foreign/merge',{}),
])
def test_every_new_endpoint_requires_identity(client,method,path,body):
    assert client.request(method,path,json=body).status_code==401
