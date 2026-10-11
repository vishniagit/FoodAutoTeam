"""Minimal employee facts for already referenced assignments, never a directory."""
from sqlalchemy import select
from sqlalchemy.orm import load_only
from ..workspace_models import Employee

MAX_IDS_PER_QUERY = 500


def referenced_employees(db, tenant, identities):
    ids = sorted({identity for identity in identities if identity is not None})
    people = {}
    for offset in range(0, len(ids), MAX_IDS_PER_QUERY):
        # Subject is used only by the existing server-side ownership check;
        # callers must expose the name, not return this object as a directory.
        rows = db.scalars(select(Employee).options(load_only(Employee.id, Employee.tenant_id,
            Employee.name, Employee.active, Employee.roles, Employee.subject, raiseload=True)).where(
                Employee.tenant_id == tenant, Employee.id.in_(ids[offset:offset + MAX_IDS_PER_QUERY])))
        people.update((row.id, row) for row in rows)
    return people
