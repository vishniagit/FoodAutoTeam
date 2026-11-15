"""Owner decision 15.11.2026: a service-owned linked source (created offline) syncs with its own payroll grant."""
from hashlib import sha256
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.models import Base
from apps.api.finance_source_models import FinancialLinkedSource as Source
from apps.api.opex_models import CashPayrollGrant
from apps.api.services import finance_source_access as access
from apps.api.services.cash_ledger import can_payroll


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def source(service_owned=True, owner=access.SERVICE_ID):
    return Source(id="s1", tenant_id="t", document_id="doc", url="https://docs.google.com/spreadsheets/d/doc/edit", name="ТОНЯ ПП",
                  owner_subject=owner, owner_roles=["finance"], configuration={"private": True, "service_owned": service_owned}, enabled=True)


def grant(db):
    db.add(CashPayrollGrant(tenant_id="t", subject_hash=sha256(access.SERVICE_ID.encode()).hexdigest(), source_ref=access.SERVICE_GRANT_REF))
    db.flush()


def test_service_owned_source_requires_its_own_grant(db):
    row = source(); db.add(row); db.flush()
    with pytest.raises(HTTPException) as error:
        access.source_owner(db, row)
    assert error.value.status_code == 403
    grant(db)
    assert access.source_owner(db, row)["id"] == access.SERVICE_ID


def test_system_owner_without_offline_flag_is_still_refused(db):
    grant(db)
    row = source(service_owned=False); db.add(row); db.flush()
    with pytest.raises(HTTPException):
        access.source_owner(db, row)


def test_payroll_only_inside_worker_scope_of_that_source(db):
    grant(db)
    row = source(); row.initial_accepted_at = None; db.add(row); db.flush()
    service = {"id": access.SERVICE_ID, "tenant_id": "t", "roles": ["finance"], "demo": False}
    assert can_payroll(db, service) is False  # no worker scope
    with access.worker_scope(row) as actor:
        assert can_payroll(db, actor) is True
    with access.worker_scope(row, applying=True) as actor:
        assert can_payroll(db, actor) is False  # automatic apply waits for initial acceptance
