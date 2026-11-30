

from uuid import uuid4
from sqlalchemy.orm import Session
from apps.api.services import access_policy_runtime as policy
from apps.api.services.access_policy import subject_hash

def configure(client, subject, version=0, **configuration):
    admin = {'id': 'synthetic-policy-admin', 'roles': ['admin'], 'tenant_id': 'demo'}
    body = policy.Input.model_validate({
        'version': version, 'identity_source': {'kind': 'manual_verified_subject', 'subject': subject},
        'configuration': {'grants': [], 'denies': [], 'blocked': False,
            'brands': {'mode': 'all'}, 'categories': {'mode': 'all'}, **configuration},
        'source_ref': 'Synthetic fixture', 'source_note': 'Declared only for automated tests',
        'idempotency_key': str(uuid4()),
    })
    with Session(client.app.state.engine) as db:
        policy.save(db, admin, subject_hash(subject), body)
        db.commit()
