import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit
from apps.api.workspace_models import DesignProject,DesignAsset,BrandPreset
from apps.api.design_revision_models import DesignProjectRevision as Revision
from apps.api.domains import design
from apps.api.services import design_revisions
from test_api import client,login
from test_crm_design import creative


def test_three_edits_keep_frozen_preset_and_full_workflow(client):
    login(client);body=creative(client);project=client.post('/design/projects',json=body).json();identity=project['id']
    for version in range(1,4):
        result=client.put('/design/projects/'+identity,json={**body,'version':version,'title':f'Edited design {version}'})
        assert result.status_code==200,result.text
    assert client.patch('/design/projects/'+identity,json={'version':4,'action':'submit'}).status_code==200
    assert client.patch('/design/projects/'+identity,json={'version':5,'action':'reject','comment':'Change caption'}).status_code==200
    assert client.patch('/design/projects/'+identity,json={'version':6,'action':'submit'}).status_code==200
    assert client.patch('/design/projects/'+identity,json={'version':7,'action':'approve'}).status_code==200
    with Session(app.state.engine) as db:
        rows=db.scalars(select(Revision).where(Revision.project_id==identity).order_by(Revision.project_version)).all()
        assert [row.action for row in rows]==['created','edited','edited','edited','submitted','rejected','submitted','approved']
        assert all(design_revisions.integrity(db,row)=='verified' for row in rows)
        assert len({row.snapshot['render_asset']['id'] for row in rows[:4]})==4
        assert rows[0].snapshot['project']['title']==body['title'] and rows[-1].snapshot['workflow']['status']=='approved'
        frozen=rows[0].snapshot['preset']['name']
    with Session(app.state.engine) as db:
        preset=db.get(BrandPreset,body['preset_id']);preset.name='Updated registered preset';preset.version+=1;db.commit()
    with Session(app.state.engine) as db:assert db.scalar(select(Revision).where(Revision.project_id==identity,Revision.project_version==1)).snapshot['preset']['name']==frozen


def test_stale_cas_and_failure_roll_back_revision_render_task_and_audit(client,monkeypatch):
    login(client);body=creative(client);identity=client.post('/design/projects',json=body).json()['id']
    with Session(app.state.engine) as db:
        before={model.__name__:len(db.scalars(select(model)).all()) for model in (Revision,DesignAsset,Audit)}
    assert client.put('/design/projects/'+identity,json={**body,'version':99}).status_code==409
    original=design.capture_transition
    def fail_after_capture(*args,**kwargs):original(*args,**kwargs);raise RuntimeError('Injected post-capture failure')
    monkeypatch.setattr(design,'capture_transition',fail_after_capture)
    with pytest.raises(RuntimeError,match='post-capture'):client.put('/design/projects/'+identity,json={**body,'version':1,'title':'Changed design'})
    with Session(app.state.engine) as db:
        assert db.get(DesignProject,identity).version==1
        assert {model.__name__:len(db.scalars(select(model)).all()) for model in (Revision,DesignAsset,Audit)}==before


def test_legacy_first_mutation_observes_only_current_version(client):
    login(client);body=creative(client)
    with Session(app.state.engine) as db:
        row=DesignProject(id='legacy',tenant_id='demo',sku_id=body['sku_id'],preset_id='missing',source_asset_id='missing',result_asset_id='missing',title='Legacy design',brief='',settings={},version=7,status='draft');db.add(row);db.commit()
    response=client.patch('/design/projects/legacy',json={'version':7,'action':'submit'});assert response.status_code==200,response.text
    with Session(app.state.engine) as db:
        rows=db.scalars(select(Revision).where(Revision.project_id=='legacy').order_by(Revision.project_version)).all()
        assert [row.project_version for row in rows]==[7,8] and rows[0].actor is None and rows[0].event_at is None
        assert rows[0].snapshot['preset'] is None and rows[1].source_state=='insufficient_sources'
