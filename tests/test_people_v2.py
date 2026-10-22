"""Team people screen: roles, sign-in, open work and what each role may change."""
from test_api import client,login


def screen(client):
    r=client.get('/v2/team/people');assert r.status_code==200,r.text
    return r.json()


def test_people_load_roles_and_release(client):
    login(client)
    eid=client.post('/employees',json={'name':'Анна Закупкина','subject':'anna-login','roles':['buyer','logistician']}).json()['id']
    baseline=next(i for i in screen(client)['items'] if i['id']==eid)
    for title,role in (('Заказать упаковку','buyer'),('Отгрузить партию','logistician')):
        assert client.post('/tasks',json={'title':title,'role':role,'due_days':2,'assignee_id':eid}).status_code==201
    d=screen(client);p=next(i for i in d['items'] if i['id']==eid)
    assert p['role_names']==['Закупщик','Логист'] and p['linked'] and p['subject']=='anna-login' and p['open']==baseline['open']+2 and p['overdue']==baseline['overdue'] and p['open_by_role']=={role:baseline['open_by_role'].get(role,0)+1 for role in ('buyer','logistician')}
    buyer=next(r for r in d['roles'] if r['key']=='buyer')
    assert 'Анна Закупкина' in buyer['people'] and 'заказы поставщикам' in buyer['changes'] and not buyer['approves']
    assert next(r for r in d['roles'] if r['key']=='head')['approves'] and 'viewer' not in [r['key'] for r in d['roles']]
    r=client.put('/employees/'+eid,json={'name':'Анна Закупкина','subject':'anna-login','roles':['buyer'],'active':True,'version':p['version']});assert r.status_code==200 and r.json()['released_tasks']==baseline['open_by_role'].get('logistician',0)+1
    p=next(i for i in screen(client)['items'] if i['id']==eid);assert p['open']==baseline['open_by_role'].get('buyer',0)+1 and p['open_by_role']=={'buyer':baseline['open_by_role'].get('buyer',0)+1}


def test_people_readers_do_not_see_sign_in(client):
    login(client)
    client.post('/employees',json={'name':'Борис Логистов','subject':'boris','roles':['logistician']})
    login(client,'designer');d=screen(client)
    assert not d['can']['write'] and all('subject' not in i for i in d['items'])
