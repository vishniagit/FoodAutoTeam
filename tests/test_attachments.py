import base64
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import struct
import zlib
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit, Task, now
from apps.api.attachment_models import Attachment
from apps.api.sample_models import SupplierSample
from apps.api.contract_models import SupplierContract
from apps.api.workspace_models import PurchaseOrder, Employee
from apps.api.services.attachments import MAX_BYTES, decode_file
from test_api import client, login


def parent(kind, tenant='demo', **extra):
    with Session(app.state.engine) as db:
        if kind == 'sample': row = SupplierSample(tenant_id=tenant, supplier_id='supplier', sku_id='sku', request_key='attachment-sample', request_hash='hash', quantity=1, due_on=date(2030,1,1), criteria=['Качество'], **extra)
        elif kind == 'contract': row = SupplierContract(tenant_id=tenant, supplier_id='supplier', reference='REF', title='Договор', terms={}, source_text='', deviations=[], **extra)
        else:
            order = PurchaseOrder(tenant_id=tenant, supplier_id='supplier', sku_id='sku', quantity=1, unit_cost=Decimal('10'), expected_on=date(2030,1,1)); db.add(order); db.flush()
            row = Task(tenant_id=tenant, title='Претензия', role='buyer', source='quality_claim', object_ref=order.id, due_at=now()+timedelta(days=1), **extra)
        db.add(row); db.commit(); return row.id


def body(version=1, data=b'Evidence report', **extra):
    return {'object_version': version, 'file_name': 'Протокол.txt', 'mime_type': 'text/plain',
            'content_base64': base64.b64encode(data).decode(), 'note': 'Ручная проверка', **extra}


@pytest.mark.parametrize('kind', ['sample','contract','quality_claim'])
def test_upload_download_parent_cas_and_deduplication(client, kind):
    login(client); identity=parent(kind); path='/attachments/'+kind+'/'+identity
    initial=client.get(path); assert initial.status_code==200 and initial.json()['can_upload']
    result=client.post(path,json=body()); assert result.status_code==201,result.text
    item=result.json()['attachment']; assert result.json()['parent_version']==2 and item['object_version']==2
    assert item['sha256']==hashlib.sha256(b'Evidence report').hexdigest()
    assert 'data' not in item
    assert client.post(path,json=body()).status_code==409
    repeat=client.post(path,json=body(version=2)); assert repeat.status_code==200 and repeat.json()['duplicate']
    assert client.get(path).json()['object_version']==2
    download=client.get('/attachments/'+item['id']+'/download')
    assert download.status_code==200 and download.content==b'Evidence report'
    assert download.headers['content-type'].startswith('text/plain') and download.headers['x-content-type-options']=='nosniff'
    assert 'attachment;' in download.headers['content-disposition'] and '%D0' in download.headers['content-disposition']
    assert download.headers['cache-control']=='no-store'
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(Attachment)).all())==1
        assert len(db.scalars(select(Audit).where(Audit.action=='attachment.created')).all())==1


@pytest.mark.parametrize('kind', ['sample','contract','quality_claim'])
def test_isolation_permissions_and_bad_file_rollback(client,kind):
    login(client); identity=parent(kind); foreign=parent(kind,'foreign'); path='/attachments/'+kind+'/'+identity
    bad=client.post(path,json=body(file_name='report.png',mime_type='image/png'))
    assert bad.status_code==422 and client.get(path).json()['object_version']==1
    assert client.get('/attachments/'+kind+'/'+foreign).status_code==404
    assert client.post('/attachments/'+kind+'/'+foreign,json=body()).status_code==404
    item=client.post(path,json=body()).json()['attachment']
    with Session(app.state.engine) as db:
        record=db.get(Attachment,item['id']); record.tenant_id='foreign'; db.commit()
    assert client.get('/attachments/'+item['id']+'/download').status_code==404
    login(client,'designer')
    assert client.get(path).status_code==403 and client.post(path,json=body(version=2)).status_code==403


@pytest.mark.parametrize('kind,status', [('contract','approved'),('contract','signed'),('sample','accepted'),('sample','rejected'),('quality_claim','done'),('quality_claim','cancelled')])
def test_terminal_parent_preserves_evidence_boundary(client,kind,status):
    login(client); identity=parent(kind,status=status); path='/attachments/'+kind+'/'+identity
    listing=client.get(path); assert listing.status_code==200 and not listing.json()['can_upload']
    assert client.post(path,json=body()).status_code==422
    assert client.get(path).json()['object_version']==1


def test_assignment_and_quality_claim_parent_link(client):
    login(client)
    with Session(app.state.engine) as db:
        person=Employee(tenant_id='demo',name='Другой закупщик',roles=['buyer'],active=True,subject='other');db.add(person);db.commit();employee_id=person.id
    identity=parent('sample',assignee_id=employee_id)
    login(client,'buyer')
    path='/attachments/sample/'+identity
    assert not client.get(path).json()['can_upload'] and client.post(path,json=body()).status_code==403
    login(client,'product_manager')
    assert client.post(path,json=body()).status_code==201
    login(client)
    claim_id=parent('quality_claim')
    with Session(app.state.engine) as db:
        task=db.get(Task,claim_id);order=db.get(PurchaseOrder,task.object_ref);order.tenant_id='foreign';db.commit()
    assert client.get('/attachments/quality_claim/'+claim_id).status_code==404
    with Session(app.state.engine) as db:
        ordinary=Task(tenant_id='demo',title='Обычная задача',role='buyer',source='manual',due_at=now());db.add(ordinary);db.commit();identity=ordinary.id
    assert client.get('/attachments/quality_claim/'+identity).status_code==404


@pytest.mark.parametrize('extra', [{'file_name':'../report.txt'}, {'file_name':'C:\\report.txt'}, {'file_name':'evil\r\n.txt'}, {'file_name':'evil\u202e.txt'}, {'mime_type':'text/html'}, {'file_name':'bad.svg','mime_type':'image/svg+xml'}, {'content_base64':'invalid!!'}, {'content_base64':base64.b64encode(b'\x00binary').decode()}, {'content_base64':base64.b64encode(b'<html>bad</html>').decode()}, {'content_base64':base64.b64encode(b'\xff').decode()}])
def test_filename_mime_and_text_validation(extra):
    values=body(**extra)
    with pytest.raises(HTTPException): decode_file(values['file_name'],values['mime_type'],values['content_base64'])


def png():
    def chunk(kind,value):return struct.pack('>I',len(value))+kind+value+struct.pack('>I',zlib.crc32(kind+value)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',32,32,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\0'*96)*32))+chunk(b'IEND',b'')


def pdf():
    prefix=b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n'
    return prefix+b'xref\n0 2\n0000000000 65535 f \n0000000009 00000 n \ntrailer\n<< /Size 2 /Root 1 0 R >>\nstartxref\n'+str(len(prefix)).encode()+b'\n%%EOF\n'


def test_binary_format_structure_and_bounds():
    for name,mime,data in [('image.png','image/png',png()),('document.pdf','application/pdf',pdf())]:
        decoded,digest=decode_file(name,mime,base64.b64encode(data).decode());assert decoded==data and len(digest)==64
        with pytest.raises(HTTPException):decode_file(name,mime,base64.b64encode(data+b'bad').decode())
    with pytest.raises(HTTPException):decode_file('report.txt','text/plain',base64.b64encode(b'a'*(MAX_BYTES+1)).decode())
    with pytest.raises(HTTPException):decode_file('photo.jpg','image/jpeg',base64.b64encode(b'\xff\xd8fake\xff\xd9').decode())


def test_download_checks_integrity_and_requires_authentication(client):
    assert client.get('/attachments/unknown/download').status_code==401
    login(client); identity=parent('contract')
    item=client.post('/attachments/contract/'+identity,json=body()).json()['attachment']
    with Session(app.state.engine) as db:
        row=db.get(Attachment,item['id']);row.data=b'changed';db.commit()
    assert client.get('/attachments/'+item['id']+'/download').status_code==409


def test_parent_claim_and_blob_rollback_when_audit_fails(client, monkeypatch):
    login(client);identity=parent('sample');path='/attachments/sample/'+identity
    def fail(*args,**kwargs): raise RuntimeError('audit unavailable')
    monkeypatch.setattr('apps.api.domains.attachments.log',fail)
    with pytest.raises(RuntimeError):client.post(path,json=body())
    assert client.get(path).json()['object_version']==1
    with Session(app.state.engine) as db:
        assert not db.scalars(select(Attachment)).all()
