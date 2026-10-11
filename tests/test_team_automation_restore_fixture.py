"""Disposable SQLite semantic seed proof; never reads current application data."""
from importlib import import_module
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session

from apps.api.models import Base, Notification
from apps.api.calendar_models import BusinessCalendar
from apps.api.personal_delivery_models import PersonalDelivery, PersonalDeliveryEvent, PersonalDeliveryPolicy
from apps.api.automatic_capture_models import CapturePolicy, CaptureConfiguration, CaptureEvidence
from apps.api.access_policy_models import AccessPolicy, AccessPolicyEvidence
from apps.api.services import automatic_capture as capture, personal_delivery as personal, access_policy_runtime as access
from apps.api.services.access_policy import subject_hash
from scripts import team_automation_restore_fixture as fixture


@pytest.fixture
def engine(tmp_path):
    import_module('apps.api.main')
    result = create_engine('sqlite:///'+str(tmp_path/'synthetic-automation.db'))
    Base.metadata.create_all(result)
    yield result
    result.dispose()


def saved_calendar(engine):
    with Session(engine) as db:
        db.add(BusinessCalendar(id='synthetic-calendar', tenant_id=fixture.TENANT, version=3,
            timezone='Europe/Moscow', workweek=[0,1,2,3,4], start_minute=540, end_minute=1080, overrides=[]))
        db.commit()


def test_fixture_actual_service_evidence_hashes_and_shared_ack_unchanged(engine):
    saved_calendar(engine);result = fixture.seed(engine)
    user={'id':fixture.SUBJECT,'tenant_id':fixture.TENANT,'roles':['buyer'],'demo':False}
    with Session(engine) as db:
        for model,count in ((PersonalDeliveryPolicy,1),(PersonalDelivery,1),(PersonalDeliveryEvent,3),
            (CapturePolicy,1),(CaptureConfiguration,1),(CaptureEvidence,1),(AccessPolicy,1),(AccessPolicyEvidence,1)):
            assert db.scalar(select(func.count()).select_from(model)) == count
        assert db.get(Notification,fixture.NOTICE).read_at is None
        delivery=db.get(PersonalDelivery,result['delivery_id'])
        assert delivery.state=='read' and delivery.version==2 and not delivery.source_financial
        for event in db.scalars(select(PersonalDeliveryEvent)):
            assert personal.digest(event.snapshot)==event.snapshot_hash
            assert event.snapshot['financial'] is False
        context=access.resolve(db,user)
        assert not context.blocked and 'notifications.read' in context.permissions and 'finance.read' not in context.permissions
        access.checked_evidence(db.get(AccessPolicyEvidence,result['access_evidence_id']))
        evidence=db.get(CaptureEvidence,result['capture_evidence_id'])
        assert evidence.snapshot_hash==capture.digest(evidence.snapshot)
        assert evidence.snapshot['calendar']['version']==3
        assert evidence.snapshot['personal_snapshot'] is False and evidence.snapshot['external_writes']==0
        assert evidence.business_period==evidence.snapshot['business_period']
        assert not evidence.snapshot['company_accepted']
        assert db.get(BusinessCalendar,'synthetic-calendar').version==3
    with pytest.raises(ValueError,match='already seeded'):fixture.seed(engine)


def test_missing_saved_calendar_fails_before_creating_identity_or_policy(engine):
    with pytest.raises(HTTPException) as caught:fixture.seed(engine)
    assert caught.value.status_code==409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PersonalDeliveryPolicy))==0
        assert db.scalar(select(func.count()).select_from(AccessPolicy))==0


def test_personal_ack_failure_rolls_back_entire_identity_access_queue_transaction(engine,monkeypatch):
    saved_calendar(engine)
    def fail(*args,**kwargs):raise RuntimeError('Synthetic rollback checkpoint')
    monkeypatch.setattr(personal,'acknowledge',fail)
    with pytest.raises(RuntimeError,match='rollback checkpoint'):fixture.seed(engine)
    with Session(engine) as db:
        for model in (PersonalDeliveryPolicy,PersonalDelivery,PersonalDeliveryEvent,AccessPolicy,AccessPolicyEvidence,CapturePolicy):
            assert db.scalar(select(func.count()).select_from(model))==0
        assert db.get(Notification,fixture.NOTICE) is None
        assert subject_hash(fixture.SUBJECT) not in db.scalars(select(AccessPolicy.subject_hash)).all()
