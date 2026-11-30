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


def test_legacy_first_mutation_observes_only_current_version(client):
    login(client);body=creative(client)
    with Session(app.state.engine) as db:
        row=DesignProject(id='legacy',tenant_id='demo',sku_id=body['sku_id'],preset_id='missing',source_asset_id='missing',result_asset_id='missing',title='Legacy design',brief='',settings={},version=7,status='draft');db.add(row);db.commit()
    response=client.patch('/v3/packaging/design/projects/legacy',json={'version':7,'action':'submit'});assert response.status_code==200,response.text
    with Session(app.state.engine) as db:
        rows=db.scalars(select(Revision).where(Revision.project_id=='legacy').order_by(Revision.project_version)).all()
        assert [row.project_version for row in rows]==[7,8] and rows[0].actor is None and rows[0].event_at is None
        assert rows[0].snapshot['preset'] is None and rows[1].source_state=='insufficient_sources'
