from datetime import date
from decimal import Decimal
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from apps.api.domains import crm, samples
from apps.api.models import Base, SKU
from apps.api.sample_models import SupplierSample
from apps.api.security import actor
from apps.api.services.employee_references import referenced_employees
from apps.api.workspace_models import Customer, Deal, Employee, Supplier


@pytest.fixture
def presenters(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'presenters.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(Customer(id='customer', tenant_id='tenant', name='Test customer', company='', email='', phone='', source='', note=''))
        db.add(SKU(id='sku', tenant_id='tenant', code='SKU', name='Product', category='food', stock=0, price=Decimal('12'), cost=Decimal('2')))
        db.add(Supplier(id='supplier', tenant_id='tenant', name='Test supplier', country='RU', language='ru', lead_days=1, moq=1, pack_size=1))
        facts = [('own', 'tenant', 'Own', 'subject', True, ['marketplace_manager', 'buyer']),
                 ('other', 'tenant', 'Other', 'other-subject', True, ['marketplace_manager', 'buyer']),
                 ('inactive', 'tenant', 'Inactive', 'subject-inactive', False, ['marketplace_manager', 'buyer']),
                 ('wrong-role', 'tenant', 'Wrong role', 'subject-wrong', True, ['designer']),
                 ('foreign', 'foreign-tenant', 'FOREIGN PRIVATE', 'foreign-private-subject', True, ['marketplace_manager', 'buyer']),
                 ('unrelated', 'tenant', 'UNRELATED PRIVATE', 'unrelated-private-subject', True, ['marketplace_manager', 'buyer'])]
        for identity, tenant, name, subject, active, roles in facts:
            db.add(Employee(id=identity, tenant_id=tenant, name=name, subject=subject, active=active, roles=roles))
        for index, assignment in enumerate(['own', 'other', 'inactive', 'wrong-role', 'foreign', 'missing', None, 'own']):
            db.add(Deal(id='deal'+str(index), tenant_id='tenant', customer_id='customer', title='Deal '+str(index),
                amount=Decimal('0.01'), owner_role='marketplace_manager', assignee_id=assignment, expected_on=date(2030, 1, 1)))
            db.add(SupplierSample(id='sample'+str(index), tenant_id='tenant', supplier_id='supplier', sku_id='sku',
                assignee_id=assignment, request_key='request-'+str(index), request_hash='a'*64, quantity=1,
                due_on=date(2030, 1, 1), criteria=['Manual check']))
        db.commit()
    app = FastAPI(); app.state.engine = engine
    app.include_router(crm.router); app.include_router(samples.router)
    user = {'id': 'subject', 'tenant_id': 'tenant', 'roles': ['marketplace_manager', 'buyer'], 'demo': True}
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app) as client:
        yield client, engine, user
    engine.dispose()


@pytest.mark.parametrize('path', ['/crm/deals', '/samples'])
def test_referenced_names_and_can_work_matrix_exact_no_actor_leak(presenters, path):
    client, engine, _ = presenters
    statements = []
    def capture(_conn, _cursor, statement, parameters, *_):
        if statement.lstrip().upper().startswith('SELECT') and 'FROM employees' in statement:
            statements.append((statement, parameters))
    event.listen(engine, 'before_cursor_execute', capture)
    try: result = client.get(path)
    finally: event.remove(engine, 'before_cursor_execute', capture)
    assert result.status_code == 200, result.text
    rows = result.json()['rows'] if path == '/crm/deals' else result.json()
    keyed = {row['assignee_id']: row for row in rows}
    permission = 'can_update' if path == '/crm/deals' else 'can_work'
    assert keyed['own'][permission] is True
    assert keyed['other'][permission] is False
    assert keyed['inactive'][permission] is False and keyed['inactive']['assignee_name'] == 'Inactive'
    assert keyed['wrong-role'][permission] is False and keyed['wrong-role']['assignee_name'] == 'Wrong role'
    assert keyed['foreign'][permission] is False and keyed['foreign']['assignee_name'] is None
    assert keyed['missing'][permission] is False and keyed['missing']['assignee_name'] is None
    assert keyed[None][permission] is True
    encoded = json.dumps(result.json())
    for secret in ('other-subject', 'foreign-private-subject', 'UNRELATED PRIVATE', 'subject-inactive', 'subject-wrong'):
        assert secret not in encoded
    assert len(statements) == 1  # No can_work fallback query for any missing reference.
    sql, parameters = statements[0]
    assert 'employees.id IN' in sql and 'employees.tenant_id =' in sql
    assert 'unrelated' not in parameters and 'tenant' in parameters
    assert 'employees.created_at' not in sql and 'employees.updated_at' not in sql
    if path == '/crm/deals':
        assert result.json()['open_amount'] == '0.08' and result.json()['won_amount'] == '0.00'


@pytest.mark.parametrize('role,path,key', [('head', '/crm/deals', 'can_update'), ('head', '/samples', 'can_work'),
                                         ('product_manager', '/crm/deals', 'can_update')])
def test_manager_and_wrong_operating_role_permissions_preserved(presenters, role, path, key):
    client, _, user = presenters
    user['roles'] = [role]
    result = client.get(path)
    assert result.status_code == 200
    rows = result.json()['rows'] if path == '/crm/deals' else result.json()
    assert all(row[key] is (role == 'head') for row in rows)


def test_role_self_subject_and_active_checks_still_use_real_employee(presenters):
    client, _, user = presenters
    user['id'] = 'other-subject'
    rows = client.get('/samples').json()
    assert next(row for row in rows if row['assignee_id'] == 'other')['can_work'] is True
    assert next(row for row in rows if row['assignee_id'] == 'own')['can_work'] is False
    user['id'] = 'subject-inactive'
    assert next(row for row in client.get('/samples').json() if row['assignee_id'] == 'inactive')['can_work'] is False


def test_batch_queries_bounded_500_and_only_referenced_ids(presenters):
    _, engine, _ = presenters
    with Session(engine) as db:
        for index in range(501):
            db.add(Employee(id='batch'+str(index), tenant_id='tenant', name='Referenced', roles=['buyer'], active=True))
        db.commit()
    statements = []
    def capture(_conn, _cursor, statement, parameters, *_):
        if 'FROM employees' in statement: statements.append((statement, parameters))
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        with Session(engine) as db:
            result = referenced_employees(db, 'tenant', ['batch'+str(index) for index in range(501)] + ['batch0', None])
    finally: event.remove(engine, 'before_cursor_execute', capture)
    assert len(result) == 501 and len(statements) == 2
    assert sorted(len(params) for _, params in statements) == [2, 501]  # tenant +1 or500 IDs
    assert 'unrelated' not in str(statements)


def test_explicit_none_prefetch_does_not_issue_missing_employee_query(presenters):
    _, engine, user = presenters
    statements = []
    def capture(_conn, _cursor, statement, *_):
        if 'FROM employees' in statement: statements.append(statement)
    with Session(engine) as db:
        sample = db.get(SupplierSample, 'sample5')
        event.listen(engine, 'before_cursor_execute', capture)
        try: result = samples.serialize(db, sample, user, employee=None)
        finally: event.remove(engine, 'before_cursor_execute', capture)
    assert result['assignee_name'] is None and result['can_work'] is False
    assert statements == []


def test_foreign_prefetched_person_never_leaks_name(presenters):
    _, engine, user = presenters
    with Session(engine) as db:
        sample = db.get(SupplierSample, 'sample4')
        foreign = db.get(Employee, 'foreign')
        result = samples.serialize(db, sample, user, employee=foreign)
    assert result['assignee_name'] is None and result['can_work'] is False
