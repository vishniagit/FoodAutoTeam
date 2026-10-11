from datetime import datetime, timezone
import hashlib

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api import security
from apps.api.domains import process_documentation, process_maps
from apps.api.models import Audit, Base, Task
from apps.api.process_map_models import ProcessMap, ProcessMapVersion
from apps.api.prompt_models import PromptFamily
from apps.api.services import process_documentation as service

XML='''<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="p" name="Synthetic">
<laneSet id="ls"><lane id="lane" name="Buyer label"><flowNodeRef>t</flowNodeRef></lane></laneSet>
<startEvent id="start"/><manualTask id="t" name="Review sample"/><exclusiveGateway id="gate"/>
<serviceTask id="unsupported" name="External step"/><endEvent id="end"/>
<sequenceFlow id="f" sourceRef="start" targetRef="t" name="Untrusted label"/>
</process></definitions>'''


@pytest.fixture
def documents():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(PromptFamily(id='family',tenant_id='one',code='test',task_code='review_tagging',data_class='internal',title='Synthetic prompt'))
        db.commit()
    app=FastAPI();app.state.engine=engine
    app.include_router(process_maps.router);app.include_router(process_documentation.router)
    user={'id':'test','tenant_id':'one','roles':['head'],'demo':False}
    app.dependency_overrides[security.actor]=lambda:user
    with TestClient(app) as client:
        payload={'title':'Current mutable title','source_note':'Synthetic source only','xml':XML,'idempotency_key':'create',
            'lane_roles':{'lane':'buyer'},'mappings':[{'node_id':'t','task_type_code':'sample_evaluation','prompt_family_id':'family'}]}
        created=client.post('/process-maps',json=payload)
        assert created.status_code==201,created.text
        yield client,engine,user,created.json()['map']['id']
    engine.dispose()


def url(identity,number=1):return f'/process-documentation/{identity}/versions/{number}'


def test_frozen_traceability_explicit_lane_r_not_catalog_role_and_no_raw_prompt(documents):
    client,engine,_,identity=documents
    response=client.get(url(identity));assert response.status_code==200
    result=response.json();row=next(row for row in result['traceability'] if row['node_id']=='t')
    assert row['raci']['R']==['buyer']  # catalog default is product_manager: never inferred as R
    assert row['raci']['A']==row['raci']['C']==row['raci']['I']==[]
    assert row['raci']['other_assignments_missing_reason']=='not_recorded_in_source_snapshot'
    assert row['prompt_family_id']=='family' and row['prompt_family_version']==1
    assert row['immutable_prompt_version_id'] is None
    assert row['task_type_code']=='sample_evaluation' and len(row['catalog_snapshot_hash'])==64
    assert not result['company_accepted'] and not result['executable'] and result['status']=='draft'
    assert result['source_sha256']==hashlib.sha256(XML.encode()).hexdigest()
    assert result['limitations']['gateway_conditions']=='not_interpreted'
    assert any(issue['code']=='unsupported_element' for issue in result['issues'])
    assert 'source_xml' not in result and 'Synthetic prompt' not in response.text and 'Current mutable title' not in response.text
    assert response.headers['cache-control']=='no-store'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Task))==0


@pytest.mark.parametrize('role',security.ROLES)
def test_actual_read_permissions_all_current_roles(documents,role):
    client,_,user,identity=documents;user['roles']=[role]
    assert client.get(url(identity)).status_code==200


def test_wrong_tenant_missing_version_revoked_permission_and_anonymous(documents,monkeypatch):
    client,_,user,identity=documents
    user['tenant_id']='two';assert client.get(url(identity)).status_code==404
    assert client.get(url(identity)+'/markdown').status_code==404
    user['tenant_id']='one';assert client.get(url(identity,99)).status_code==404
    assert client.get(url(identity,0)).status_code==422
    user['roles']=['buyer'];monkeypatch.setitem(security.PERMISSIONS,'buyer',security.PERMISSIONS['buyer']-{'tasks.read'})
    assert client.get(url(identity)).status_code==403
    assert client.get(url(identity)+'/markdown').status_code==403
    client.app.dependency_overrides.clear();assert client.get(url(identity)).status_code==401


def test_old_document_bytes_unchanged_after_latest_title_role_and_prompt_change(documents):
    client,engine,_,identity=documents
    before=client.get(url(identity)).content;md=client.get(url(identity)+'/markdown').content
    payload={'version':1,'source_note':'Changed manual map','xml':XML.replace('Review sample','New source title'),
        'lane_roles':{'lane':'head'},'mappings':[],'idempotency_key':'second'}
    assert client.post(f'/process-maps/{identity}/versions',json=payload).status_code==200
    with Session(engine) as db:
        db.get(ProcessMap,identity).title='Changed mutable title'
        db.get(PromptFamily,'family').title='SECRET RAW CURRENT PROMPT'
        db.get(PromptFamily,'family').version=99
        db.commit()
    assert client.get(url(identity)).content==before
    assert client.get(url(identity)+'/markdown').content==md
    result=client.get(url(identity,2)).json()
    assert result['document_hash']!=client.get(url(identity)).json()['document_hash']
    assert next(row for row in result['traceability'] if row['node_id']=='t')['raci']['R']==['head']


def test_reads_have_no_dml_and_stable_hash(documents):
    client,engine,_,identity=documents;queries=[]
    def capture(_,__,statement,___,____,_____):queries.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        first=client.get(url(identity));second=client.get(url(identity));download=client.get(url(identity)+'/markdown')
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert first.content==second.content and download.status_code==200
    assert all(statement.lstrip().upper().startswith('SELECT') for statement in queries)
    assert len(queries)==3
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit))==1
    assert download.headers['cache-control']=='no-store' and download.headers['x-content-type-options']=='nosniff'
    assert 'attachment;' in download.headers['content-disposition'] and 'utf-8' in download.headers['content-type']


def test_missing_explicit_lane_role_is_not_inferred_from_name_or_task_template(documents):
    client,_,_,identity=documents
    assert client.post(f'/process-maps/{identity}/versions',json={'version':1,'source_note':'No explicit assignment',
        'lane_roles':{},'mappings':[{'node_id':'t','task_type_code':'sample_evaluation'}],'idempotency_key':'unmapped'}).status_code==200
    row=next(row for row in client.get(url(identity,2)).json()['traceability'] if row['node_id']=='t')
    assert row['raci']['R']==[] and row['raci']['responsible_missing_reason']=='no_explicit_lane_role'
    assert row['task_type_code']=='sample_evaluation' and row['prompt_family_id'] is None


def test_markdown_names_are_literal_not_html_links_tables_or_newline_instructions(documents):
    client,engine,_,identity=documents
    hostile='&lt;script&gt; | [go](https://evil.test/) `code`&#13;&#10;# instruction &amp; source'
    payload={'version':1,'source_note':'Escape fixture','xml':XML.replace('Review sample',hostile),
        'lane_roles':{},'mappings':[],'idempotency_key':'escaping'}
    assert client.post(f'/process-maps/{identity}/versions',json=payload).status_code==200
    markdown=client.get(url(identity,2)+'/markdown').content.decode('utf-8')
    assert '<script>' not in markdown and '[go](https://' not in markdown and '\n# instruction' not in markdown
    assert '&lt;script&gt;' in markdown and '\\|' in markdown and '\\`code\\`' in markdown
    assert 'https&#58;' in markdown and '\\[go\\]' in markdown
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ProcessMapVersion))==2


def test_bounds_fail_without_partial_documents(documents,monkeypatch):
    client,_,_,identity=documents
    monkeypatch.setitem(service.LIMITS,'nodes',2)
    assert client.get(url(identity)).status_code==422
    monkeypatch.setitem(service.LIMITS,'nodes',1000);monkeypatch.setattr(service,'MAX_BYTES',32)
    assert client.get(url(identity)).status_code==422
    assert client.get(url(identity)+'/markdown').status_code==422


def test_utf8_snapshot_without_current_clock(documents):
    _,engine,_,identity=documents
    with Session(engine) as db:
        version=db.scalar(select(ProcessMapVersion).where(ProcessMapVersion.map_id==identity))
        assert service.build_document(version)['created_at'].startswith(version.created_at.date().isoformat())
        document=service.build_document(version)
    data=service.markdown(document)
    assert 'Черновик'.encode() in data
    assert datetime.fromisoformat(document['created_at']).tzinfo==timezone.utc
