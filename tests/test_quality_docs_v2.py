"""Quality documents by product: missing, valid, soon and expired."""
from datetime import timedelta
from uuid import uuid4
from test_api import client,login
# Business days are Moscow days, as in the service.
from apps.api.services.recurring_v2 import today


def screen(client):
    r=client.get('/v2/products/documents');assert r.status_code==200,r.text
    return r.json()


def test_documents_state_per_product(client):
    login(client)
    make=lambda name:client.post('/catalog',json={'code':'D'+uuid4().hex[:6],'name':name,'category':'Тест','brand':'','price':'100','cost':'40','channels':[]}).json()['id']
    a,b,c=make('Документы А'),make('Документы Б'),make('Документы В')
    t=today()
    doc=lambda sku,kind,f,u:client.post('/master-data/documents',json={'sku_id':sku,'kind':kind,'number':'№'+uuid4().hex[:6],'valid_from':f.isoformat(),'valid_until':u.isoformat(),'file_ref':'https://docs.example/'+uuid4().hex[:4]})
    assert doc(a,'declaration',t-timedelta(days=300),t+timedelta(days=400)).status_code==201
    assert doc(b,'certificate',t-timedelta(days=300),t+timedelta(days=20)).status_code==201
    assert doc(c,'certificate',t-timedelta(days=500),t-timedelta(days=5)).status_code==201
    assert doc(c,'test_report',t-timedelta(days=10),t+timedelta(days=300)).status_code==201
    d=screen(client);by={i['sku_id']:i for i in d['items']}
    assert by[a]['state']=='valid' and by[b]['state']=='soon' and by[b]['days_left']==20 and by[c]['state']=='expired'
    assert by[c]['documents'][0]['kind_name']=='Протокол испытаний' and d['can']['write'] and d['summary']['expired']>=1
    states=[i['state'] for i in d['items']];assert states.index('expired')<states.index('soon')<states.index('valid')
    login(client,'finance');assert client.get('/v2/products/documents').status_code==403
