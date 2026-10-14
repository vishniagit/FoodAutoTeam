"""Knowledge base screen: current text, review flags, history and role-filtered reading."""
from datetime import timedelta
from apps.api.models import now
from test_api import client,login


def screen(client):
    r=client.get('/v2/team/knowledge');assert r.status_code==200,r.text
    return r.json()


def doc(code,title,review_days,roles):
    today=now().date()
    return {'code':code,'title':title,'owner':'Руководитель','source_ref':'Решение команды',
        'effective_from':str(today-timedelta(days=30)),'review_on':str(today+timedelta(days=review_days)),'access_roles':roles,
        'sections':[{'key':'s1','title':'Порядок действий','text':'Проверить документы партии и срок годности.'}]}


def test_knowledge_screen_orders_by_review_and_filters_by_role(client):
    login(client)
    fresh=client.post('/knowledge',json=doc('kb-fresh','Анкета поставщика',90,['head','buyer'])).json()['document']
    client.post('/knowledge',json=doc('kb-soon','Приёмка партии',5,['head','logistician']))
    client.post('/knowledge',json=doc('kb-stale','Выпуск новинки',-1,['head']))
    data=screen(client);assert data['can']['write'] and data['roles']['buyer']=='Закупщик'
    mine=[i for i in data['items'] if i['code'].startswith('kb-')]
    assert [(i['title'],i['review']) for i in mine]==[('Выпуск новинки','stale'),('Приёмка партии','soon'),('Анкета поставщика','ok')]
    assert mine[2]['sections'][0]['title']=='Порядок действий' and mine[2]['history'][0]['current']
    payload=doc('kb-fresh','Анкета поставщика',90,['head','buyer']);payload.pop('code')
    payload['sections'].append({'key':'s2','title':'Документы','text':'Декларация соответствия и протоколы испытаний.'})
    r=client.post(f"/knowledge/{fresh['id']}/versions",json=payload|{'version':fresh['version']});assert r.status_code==201,r.text
    row=next(i for i in screen(client)['items'] if i['code']=='kb-fresh')
    assert row['revision']==2 and len(row['sections'])==2 and [h['revision'] for h in row['history']]==[2,1]
    login(client,'buyer');data=screen(client);codes={i['code'] for i in data['items']}
    assert 'kb-fresh' in codes and 'kb-soon' not in codes and 'kb-stale' not in codes and not data['can']['write']
