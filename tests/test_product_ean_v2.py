"""Product data form changes the barcode: checked, unique, clearable, and left alone when not sent."""
from test_api import client,login


def ean13(base):
    s=sum(int(d)*(1 if i%2==0 else 3) for i,d in enumerate(base));return base+str((-s)%10)


def test_product_ean_edit(client):
    login(client);items=client.get('/v2/products?status=').json()['items'];p,q=items[0],items[1]
    def edit(x,**kw):
        cur=client.get('/v2/products/'+x['id']+'/summary').json()
        return client.patch('/v2/products/'+x['id']+'/data',json={'version':cur['version'],'name':cur['name'],'category':cur['category'],'brand':cur.get('brand') or '',**kw})
    code=ean13('460123456789')
    assert edit(p,ean='4601234567890' if code!='4601234567890' else '4601234567891').status_code==422
    r=edit(p,ean=code);assert r.status_code==200,r.text
    assert client.get('/v2/products/'+p['id']+'/summary').json()['ean']==code
    clash=edit(q,ean=code);assert clash.status_code==409 and 'штрихкод' in clash.json()['detail']
    assert edit(p).status_code==200 and client.get('/v2/products/'+p['id']+'/summary').json()['ean']==code
    assert edit(p,ean='').status_code==200 and client.get('/v2/products/'+p['id']+'/summary').json()['ean'] is None
