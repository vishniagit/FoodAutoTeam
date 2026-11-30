"""Marketplace card audit and linked content tasks from synthetic captures."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import SKU, Task
from apps.api.marketplace_work_models import MarketplaceOffer as Offer
from test_api import client, login
from test_marketplace_work import DAY, capture, finish, setup, wb


def test_content_audit_checks_wb_cards(client,monkeypatch):
    from apps.api.services import content_v2
    monkeypatch.setattr(content_v2,'moscow_today',lambda:DAY)
    accounts=setup(client,monkeypatch)
    full=[{'name':n,'value':v} for n,v in (('Состав',['вода']),('Срок годности',['12 месяцев']),('Вес товара без упаковки (г)',300),('Энергетическая ценность калории (на 100 гр.)',120),
        ('Пищевая ценность белки',1),('Пищевая ценность жиры',2),('Пищевая ценность углеводы',3),('Номер декларации соответствия',['ЕАЭС N RU Д-RU']),('Дата окончания действия сертификата/декларации',['2026-11-01']))]
    good={'nmID':1,'vendorCode':'A','title':'Хорошая','subjectName':'Зефир','photos':[{'c246x328':'https://img/1.webp'}]*6,'description':'х'*1200,'characteristics':full,'dimensions':{'isValid':True},'sizes':[]}
    bad={'nmID':2,'vendorCode':'B','title':'Плохая','subjectName':'Мармелад','photos':[{}]*2,'description':'коротко','characteristics':full[:2],'dimensions':{'isValid':False},
         'documents':{'overallVerdict':{'reason':'documents_missing'}},'sizes':[]}
    water={**good,'nmID':3,'title':'Вода','subjectName':'Вода питьевая','characteristics':[c for c in full if 'ценность' not in c['name']]}
    finish(capture(client,accounts['wb'],'catalog'),[good,bad,water])
    data=client.get('/v2/products/content-audit').json()
    by={i['external_id']:i for i in data['items']}
    assert data['cards']==3 and data['items'][0]['external_id']=='2' and data['providers']['wb']['cards']==3 and data['providers']['ozon']['cards']==0
    assert {x['code'] for x in by['1']['issues']}=={'no_video','declaration_expiring'} and by['1']['photo_url']=='https://img/1.webp'
    codes={x['code']:x for x in by['2']['issues']}
    assert set(codes)=={'few_photos','short_description','missing_fields','documents','dimensions','no_video'} and by['2']['errors']==2
    assert codes['missing_fields']['detail']=='Вес или объём, Калорийность, Белки, жиры, углеводы, Номер декларации'
    # Water has no nutrition facts to fill.
    assert {x['code'] for x in by['3']['issues']}=={'no_video','declaration_expiring'}
    assert data['summary']['documents']==1 and data['clean']==0
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S9'));rule.mode='active';db.flush()
        # Problems group by type; short descriptions without sales stay out.
        assert run(db,rule)['created']==2
        grouped=list(db.scalars(select(Task).where(Task.source=='v2.s9')))
        assert {t.object_ref for t in grouped}=={'issue:wb:documents','issue:wb:dimensions'}
        labels=' '.join(row['label'] for task in grouped for row in task.sla_snapshot['signal_group']['items'])
        assert 'WB 2' in labels and 'WB не принял документы' in labels and 'Габариты' in labels and 'описание' not in labels
        db.rollback()
    login(client,'buyer');assert client.get('/v2/products/content-audit').status_code==403


def test_content_audit_checks_ozon_cards(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    def attrs(**values):return [{'id':k,'complex_id':0,'values':[{'dictionary_value_id':0,'value':v}]} for k,v in values.items()]
    food={8050:'вода, сахар',7578:'365',4383:'300',7609:'120',7584:'1',7585:'2',7586:'3'}
    listing=[{'id':10,'sku':101,'offer_id':'A','name':'Хорошая','images':['i']*6,'primary_image':['p'],'statuses':{'moderate_status':'approved','validation_status':'success'},'errors':[],'sources':[{'sku':101}]},
             {'id':20,'sku':202,'offer_id':'B','name':'Плохая','images':[],'primary_image':[],'statuses':{'moderate_status':'declined','status_name':'Не прошёл модерацию'},
              'errors':[{'code':'x','level':'ERROR_LEVEL_ERROR','texts':{'short_description':'Неверная категория'}}],'sources':[{'sku':202}]},
             {'id':30,'sku':303,'offer_id':'C','name':'Вода питьевая','images':['i']*2,'primary_image':['p'],'statuses':{},'errors':[],'sources':[{'sku':303}]},
             {'id':40,'sku':404,'offer_id':'D','name':'В архиве','is_archived':True,'images':[],'statuses':{},'errors':[],'sources':[{'sku':404}]}]
    size={'height':10,'depth':10,'width':10,'weight':300}
    content=[{'id':10,'sku':101,'images':['i']*6,'primary_image':'p','attributes':attrs(**{str(k):v for k,v in food.items()},**{'4191':'<p>'+'х'*1200+'</p>'}),
              'complex_attributes':[{'id':21841,'values':[{'value':'v'}]}],**size},
             {'id':20,'sku':202,'images':[],'attributes':attrs(**{'4191':'коротко','8050':'вода'}),'complex_attributes':[],'height':0,'depth':0,'width':0,'weight':0},
             {'id':30,'sku':303,'images':['i']*2,'primary_image':'p','attributes':attrs(**{'8050':'вода','7578':'365','8163':'500','11254':'{}'}),'complex_attributes':[],**size}]
    for row in content:row['attributes']=[{**a,'id':int(a['id'])} for a in row['attributes']]
    scores=[{'sku':202,'rating':12,'groups':[{'key':'media','name':'Медиа','rating':10,'weight':45,'improve_attributes':[{'id':4195,'name':'Изображения'}]},
                                            {'key':'text','name':'Текстовое описание','rating':0,'weight':25,'improve_attributes':[{'id':4191,'name':'Аннотация'}]}]},
            {'sku':101,'rating':90,'groups':[]}]
    finish(capture(client,accounts['ozon'],'catalog'),listing+content+scores)
    with Session(app.state.engine) as db:
        # Content rows are not catalog offers.
        assert sorted(db.scalars(select(Offer.external_sku).where(Offer.account_id==accounts['ozon']['id'])))==['101','202','303','404']
    data=client.get('/v2/products/content-audit').json()
    by={i['external_id']:i for i in data['items']}
    assert set(by)=={'101','202','303'} and {k:v for k,v in data['providers']['ozon'].items() if k!='loaded_at'}=={'cards':3,'clean':1,'content_rating':51.0,'low_rating':1}
    assert by['303']['content_rating'] is None and by['202']['content_rating']['rating']==12
    assert by['202']['content_rating']['groups'][0]=={'key':'media','name':'Медиа','rating':10,'weight':45,'improve':['Изображения'],'gain':40.5}
    assert by['101']['issues']==[] and by['101']['photos']==7 and by['101']['video'] and by['101']['url']=='https://www.ozon.ru/product/101/' and by['101']['ref']=='ozon:'+accounts['ozon']['id']+':101'
    codes={x['code']:x for x in by['202']['issues']}
    assert set(codes)=={'no_photos','short_description','missing_fields','moderation','dimensions','no_video'}
    assert codes['moderation']['detail']=='Не прошёл модерацию; Неверная категория' and codes['missing_fields']['detail']=='Срок годности, Вес или объём, Калорийность, Белки, жиры, углеводы'
    # Water needs no nutrition facts; rich content stands in for the description.
    assert {x['code'] for x in by['303']['issues']}=={'few_photos','no_video'}
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S9'));rule.mode='active';db.flush()
        assert run(db,rule)['created']==2
        grouped=list(db.scalars(select(Task).where(Task.source=='v2.s9')))
        assert {t.object_ref for t in grouped}=={'issue:ozon:moderation','issue:ozon:dimensions'}
        labels=' '.join(row['label'] for task in grouped for row in task.sla_snapshot['signal_group']['items'])
        assert 'OZON 202' in labels and 'Ozon не пропустил карточку' in labels
        db.rollback()


def test_product_content_documents_and_content_task(client,monkeypatch):
    from apps.api.services import content_v2
    monkeypatch.setattr(content_v2,'moscow_today',lambda:DAY)
    accounts=setup(client,monkeypatch)
    soon=(DAY+timedelta(days=30)).strftime('%d.%m.%Y')
    chars=[{'name':n,'value':v} for n,v in (('Состав',['вода']),('Срок годности',['12 месяцев']),('Номер декларации соответствия',['ЕАЭС N RU Д-1']),
        ('Дата регистрации сертификата/декларации',['01.02.2026']),('Дата окончания действия сертификата/декларации',[soon]))]
    card={'nmID':7,'vendorCode':'ST-7','title':'Зефир','subjectName':'Зефир','photos':[{}]*2,'description':'х'*1200,'characteristics':chars,
          'documents':{'overallVerdict':{'status':1,'reason':''}},'sizes':[]}
    finish(capture(client,accounts['wb'],'catalog'),[card])
    item=client.get('/v2/products/content-audit').json()['items'][0]
    sku=item['sku_id'];assert sku and item['task_ref']==sku+':wb:'+accounts['wb']['id']+':7'
    # WB writes declaration dates as dd.mm.yyyy.
    assert {x['code'] for x in item['issues']}>={'few_photos','missing_fields','declaration_expiring'}
    data=client.get('/v2/products/'+sku+'/content').json()
    facts={f['label']:f['value'] for f in data['cards'][0]['facts']}
    assert len(data['cards'])==1 and facts['Состав']=='вода' and facts['Калорийность на 100 г'] is None and data['cards'][0]['task'] is None
    docs=client.get('/v2/products/'+sku+'/documents').json()
    assert docs['declarations'][0]|{'cards':None}=={'number':'ЕАЭС N RU Д-1','registered':'2026-02-01','until':str(DAY+timedelta(days=30)),'expired':False,'expiring':True,'verdict':'документы приняты','cards':None}
    result=client.post('/v2/products/content/task',json={'ref':item['task_ref'],'role':'designer','note':''})
    assert result.status_code==200,result.text
    body=result.json();assert body['external_writes']==0 and body['role']=='designer' and body['title'].startswith('Контент WB 7 · Зефир: Мало фото')
    # The same card again: the open task is reused and handed to another role.
    again=client.post('/v2/products/content/task',json={'ref':item['task_ref'],'role':'product_manager','note':'заполнить КБЖУ'}).json()
    assert again['task_id']==body['task_id'] and again['role']=='product_manager' and again['title']=='Контент WB 7 · Зефир: заполнить КБЖУ'
    assert client.get('/v2/products/'+sku+'/content').json()['cards'][0]['task']['id']==body['task_id']
    assert client.post('/v2/products/content/task',json={'ref':'nope:wb:1','role':'designer'}).status_code==404
    login(client,'marketplace_manager')
    assert client.post('/v2/products/content/task',json={'ref':item['task_ref']}).status_code==403
    assert client.get('/v2/products/'+sku+'/content').status_code==403 and client.get('/v2/products/'+sku+'/documents').status_code==200
