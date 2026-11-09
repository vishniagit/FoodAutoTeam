"""Real locking and immutable evidence in a disposable PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from test_postgres import postgres
from test_discovery_selection import inputs
from apps.api.discovery_models import DiscoverySearch, DiscoveryCandidate, DiscoveryAssessment
from apps.api.discovery_selection_schemas import AssessmentInputs, AssessmentSave
from apps.api.services import discovery_selection as service


def test_concurrent_assessments_preserve_one_revision_and_database_immutability(postgres):
    user = {'id': 'test', 'roles': ['head'], 'tenant_id': 'one'}
    with Session(postgres) as db:
        search = DiscoverySearch(tenant_id='one', creator='test', actor_roles=['head'], request_key=str(uuid4()),
            request_hash='test', brief={'mode': 'opportunities'}, status='completed', sources=[])
        db.add(search); db.flush()
        row = DiscoveryCandidate(tenant_id='one', search_id=search.id, identity_key='candidate', name='Гранола новая',
            source_url='https://factory.example/', summary='Новый вкус', facts=[], unknowns=[])
        db.add(row); db.commit(); identity = row.id
    def write(index):
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='15s'"))
            row = db.get(DiscoveryCandidate, identity)
            body_inputs = AssessmentInputs(**inputs(price=str(500 + index)))
            preview = service.preview(db, user, row, body_inputs)
            try:
                result = service.save(db, user, row, AssessmentSave(inputs=body_inputs, version=1,
                    request_key=str(uuid4()), preview_hash=preview['preview_hash']))
                db.commit(); return result['revision']
            except HTTPException as error:
                db.rollback(); return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(write, range(2)))
    assert sorted(results) == [1, 409]
    with Session(postgres) as db:
        assert len(list(db.scalars(select(DiscoveryAssessment)))) == 1
    with pytest.raises(Exception, match='append-only'):
        with postgres.begin() as connection: connection.execute(text('DELETE FROM discovery_assessments'))
