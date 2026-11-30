"""User workflows for the repaired product workspace."""
import base64
from datetime import date, timedelta
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
import pytest
from apps.api.models import Base, SKU, Task
from apps.api.content_quality_models import ContentRequirement
from apps.api.approval_policy_models import ApprovalPolicy, ApprovalExecution, ApprovalPolicyBinding
from apps.api.workspace_models import Employee, QualityDocument
from apps.api.security import actor
from apps.api.domains import product_documents, attachments, sku_attributes, growth, food_specs
from apps.api.services import tasks_v2
from apps.api.services.product_template import workbook_bytes, COLUMNS
from test_sku_matrix import matrix_api

def doc_body():
    return {'sku_id':'sku','kind':'declaration','number':'DECL-01','valid_from':date.today().isoformat(),'valid_until':(date.today()+timedelta(days=365)).isoformat(),'file_ref':'https://example.com/doc.pdf','request_id':str(uuid4())}

def pdf():
    # A minimal structured PDF accepted by the existing signature validator.
    return b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\nxref\n0 1\n0000000000 65535 f\ntrailer\n<< /Root 1 0 R >>\nstartxref\n50\n%%EOF'

def test_document_body_budget_is_separate_from_normal_requests():
    import asyncio
    from types import SimpleNamespace
    from apps.api.services.request_body_limit import RequestBodyLimitMiddleware
    called=[];sent=[]
    async def downstream(scope,receive,send):called.append((await receive())['body'])
    async def send(message):sent.append(message)
    async def receive():return {'type':'http.request','body':b'x'*2048,'more_body':False}
    state=SimpleNamespace(request_body_limit=1024,document_upload_body_limit=4096)
    base={'type':'http','headers':[(b'content-length',b'2048')],'method':'POST','app':SimpleNamespace(state=state)}
    asyncio.run(RequestBodyLimitMiddleware(downstream)({**base,'path':'/product-documents'},receive,send))
    assert called==[b'x'*2048] and not sent
    called.clear()
    asyncio.run(RequestBodyLimitMiddleware(downstream)({**base,'path':'/tasks'},receive,send))
    assert not called and sent[0]['status']==413
