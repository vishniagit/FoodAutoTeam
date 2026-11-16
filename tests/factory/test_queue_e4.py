"""E4 queue contract against local snapshots. Network is blocked by conftest."""
from datetime import timedelta
from sqlalchemy import event, select
from sqlalchemy.orm import Session
from apps.api.models import SKU, Task, now
from apps.api.workspace_models import Employee
from apps.api.workspace_v2_models import WorkspaceProductDetail
from apps.api.mp_action_models import MPAction
from apps.api.marketplace_work_models import MarketplaceOffer, MarketplaceJob, MarketplacePage
from apps.api.services import content_v2


def install_queue(client, count=101):
    with Session(client.app.state.engine) as db:
        db.add(Employee(id='artist', tenant_id='test', subject='artist-sub', name='Анна', roles=['designer']))
        db.add(WorkspaceProductDetail(tenant_id='test', sku_id='sku', photo_url='/local-photo'))
        for index in range(count):
            db.add(MPAction(id=f'action-{index:03}', tenant_id='test', provider='wb' if index % 2 else 'ozon',
                kind='card_update', subject='sku', payload={'factory': {'sku_id': 'sku'}},
                preview={'validation_errors': ['Нужен состав'] if index % 3 == 0 else []}, response={}, request={},
                status='failed' if index == 2 else 'draft', error='Ошибка P7' if index == 2 else None,
                created_by='owner', updated_at=now()-timedelta(minutes=index+1)))
        db.add(Task(id='assigned', tenant_id='test', title='Карточка', role='designer', source=content_v2.TASK_SOURCE,
            object_ref='mp_action:action-001', assignee_id='artist', due_at=now()+timedelta(days=1)))
        db.commit()


def test_queue_fields_filters_counters_and_next_steps(seeded):
    install_queue(seeded)
    page = seeded.get('/v3/factory/queue', params={'limit':100}).json()
    assert len(page['items']) == 100 and page['next_cursor']
    item = next(i for i in page['items'] if i['id'] == 'action-001')
    assert item['sku_code'] == 'P10a-1' and item['photo_url'] == '/local-photo'
    assert item['assignee_id'] == 'artist' and item['assignee_name'] == 'Анна' and item['due_at']
    assert item['next_step'] == 'confirmation' and item['updated_at'] and item['rating'] is None
    issues = seeded.get('/v3/factory/queue?has_issues=true&limit=100').json()
    assert all(i['issues'] for i in issues['items'])
    assert sum(issues['stage_counts'].values()) == issues['total']
    assert sum(issues['provider_counts'].values()) == issues['total']
    assert any(i['next_step'] == 'validation' for i in issues['items'])
    assert any(i['next_step'] == 'status' and i['issues'][0]['code'] == 'p7_error' for i in issues['items'])
    selected = seeded.get('/v3/factory/queue?provider=wb&stage=confirmation&assignee=artist&q=P10a-1').json()
    assert [i['id'] for i in selected['items']] == ['action-001']
    assert seeded.get('/v3/factory/queue?assignee=unassigned&has_issues=false').json()['items']
    assert seeded.get('/v3/factory/queue?q=missing').json()['reason']
    assert seeded.get('/v3/factory/queue?limit=101').status_code == 422
    assert seeded.get('/v3/factory/queue?stage=garbage').status_code == 422


def test_queue_keyset_no_duplicates_scope_and_permissions(seeded):
    install_queue(seeded)
    seen = []; cursor = None
    while True:
        params = {'limit':19}
        if cursor: params['cursor'] = cursor
        response = seeded.get('/v3/factory/queue', params=params)
        assert response.status_code == 200, response.text
        page = response.json()
        seen.extend(i['id'] for i in page['items'])
        cursor = page['next_cursor']
        if not cursor: break
    assert len(seen) == len(set(seen)) == page['total']
    cursor = seeded.get('/v3/factory/queue?limit=1').json()['next_cursor']
    assert seeded.get('/v3/factory/queue',params={'cursor':cursor,'q':'new'}).status_code == 422
    seeded.app.state.user['tenant_id'] = 'other'
    assert seeded.get('/v3/factory/queue').json()['items'] == []
    assert seeded.get('/v3/factory/queue',params={'cursor':cursor}).status_code == 422
    seeded.app.state.user['roles'] = ['viewer']
    assert seeded.get('/v3/factory/queue').status_code == 403


def test_one_and_100_snapshot_cards_have_same_sql_count(seeded):
    engine = seeded.app.state.engine
    def seed(count):
        with Session(engine) as db:
            for index in range(count):
                identity=f'queue-sku-{index}'
                if db.get(SKU,identity) is None:
                    db.add(SKU(id=identity,tenant_id='test',code=f'Q-{index+1}',name=f'Карточка {index+1}',
                        category='Еда',stock=0,price=100,cost=20,status='active'))
                    db.add(MarketplaceOffer(tenant_id='test',account_id='wb',external_sku=str(index+1),
                        article=f'Q-{index+1}',name=f'Карточка {index+1}',sku_id=identity))
            identity=f'queue-snapshot-{count}'
            db.add(MarketplaceJob(id=identity,tenant_id='test',account_id='wb',stream_id='catalog-wb',
                kind='catalog',since=now().date(),until=now().date(),status='done',next_attempt_at=now()))
            db.add(MarketplacePage(tenant_id='test',job_id=identity,number=1,request_cursor={},next_cursor={},
                payload=[{'nmID':i+1,'title':f'Карточка {i+1}','vendorCode':f'Q-{i+1}','photos':[],'description':''} for i in range(count)],payload_hash='fixture'))
            db.commit()
    def measure():
        statements=[]
        def record(_c,_cur,statement,*_args): statements.append(statement)
        event.listen(engine,'before_cursor_execute',record)
        try:
            response=seeded.get('/v3/factory/queue?limit=100')
            assert response.status_code==200,response.text
            return len(statements),response.json()
        finally: event.remove(engine,'before_cursor_execute',record)
    seed(1); one,_ = measure()
    seed(100); hundred,page = measure()
    assert len(page['items'])==100 and page['total']==100
    assert all(i['next_step']=='photos' and i['issues'] for i in page['items'])
    assert one == hundred and hundred <= 20, (one,hundred)
    print(f'E4 SQL: 1 card={one}, 100 cards={hundred}')


def test_validation_opens_missing_photo_or_content_and_task_acl(seeded):
    install_queue(seeded, 3)
    with Session(seeded.app.state.engine) as db:
        action=db.get(MPAction,'action-000')
        action.payload={'factory':{'sku_id':'sku','form':{'description':'Описание','photos':[]}}}
        db.commit()
    item=next(i for i in seeded.get('/v3/factory/queue').json()['items'] if i['id']=='action-000')
    assert item['stage']=='validation' and item['next_step']=='photos'
    assert any(i['code']=='no_photos' and i['severity']=='error' for i in item['issues'])
    with Session(seeded.app.state.engine) as db:
        action=db.get(MPAction,'action-000')
        action.payload={'factory':{'sku_id':'sku','form':{'description':'','photos':[{'url':'/photo'}]}}}
        db.commit()
    assert next(i for i in seeded.get('/v3/factory/queue').json()['items'] if i['id']=='action-000')['next_step']=='content'
    seeded.app.state.user['roles']=['marketplace_manager']
    page=seeded.get('/v3/factory/queue').json()
    assert not page['assignees']
    assert next(i for i in page['items'] if i['id']=='action-001')['assignee_id'] is None
