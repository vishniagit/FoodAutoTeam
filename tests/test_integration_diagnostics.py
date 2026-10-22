from datetime import timedelta
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceStream as Stream,MarketplaceJob as Job


def test_status_distinguishes_quota_failure_denial_and_disabled(client):
    account,*_=sources()
    cases=[('finance',True,'Площадка ограничила запросы. Повторите через 278 мин.','retry','waiting'),
           ('prices',True,'Нет связи с API площадки.','retry','error'),
           ('stocks',True,'Ключ отклонён или не имеет права на чтение отчёта.','failed','denied'),
           ('reviews',False,'Нет доступа к кабинету.','failed','off')]
    with Session(app.state.engine) as db:
        for kind,enabled,error,state,_ in cases:
            stream=Stream(tenant_id='demo',account_id=account,kind=kind,enabled=enabled,interval_minutes=60,error=error)
            db.add(stream);db.flush()
            db.add(Job(tenant_id='demo',account_id=account,stream_id=stream.id,kind=kind,since=now().date(),until=now().date(),
                status=state,next_attempt_at=now()+timedelta(hours=1),error=error))
        db.commit()
    login(client)
    response=client.get('/v2/integrations/status');assert response.status_code==200,response.text
    data={row['kind']:row for row in response.json()['items']}
    for kind,_,_,_,expected in cases: assert data[kind]['status']==expected
    assert data['finance']['next_attempt_at'] and not data['finance']['status_detail']
    overview=client.get('/v2/settings/overview').json()
    finance=next(row for row in overview['streams'] if row['kind']=='finance')
    assert finance['state']=='warning' and finance['waiting'] and finance['next_attempt_at']
    assert '278' not in finance['error']
    assert all('финансовый отчёт' not in row['note'].casefold() for row in overview['owner'] if row['key']=='wb_token')
    assert data['stocks']['owner_role']=='admin' and 'ключ' in data['stocks']['next_step'].lower()
