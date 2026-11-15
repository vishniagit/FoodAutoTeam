"""R4: every /v3 method × all ten roles; additions/removed guards fail closed.

Service-level ACLs still have their domain tests. This matrix pins the complete
HTTP guard surface, tests each declared guard for each role and checks that no
private route loses its actor dependency.
"""
import importlib.util
import json
from pathlib import Path
import pytest
from fastapi import HTTPException
from apps.api.main import app
from apps.api.security import PERMISSIONS, ROLES

path = Path('docs/platform/reviews/R4-route-matrix.py')
spec = importlib.util.spec_from_file_location('r4_matrix', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
ROWS = list(module.matrix(app))
BASELINE = json.loads(Path('tests/fixtures/platform_f4_route_matrix.json').read_text())
PUBLIC = {'POST /v3/auth/accept-invite'}


def test_all_v3_routes_have_reviewed_guards():
    actual = {r['route']: {k: r[k] for k in ('actor', 'permissions', 'handler')} for r in ROWS}
    assert actual == BASELINE, 'Review additions and guard changes before updating the R4 matrix'
    assert len(actual) >= 550
    assert {r['route'] for r in ROWS if not r['actor']} == PUBLIC


@pytest.mark.parametrize('role', ROLES)
@pytest.mark.parametrize('row', ROWS, ids=lambda row: row['route'])
def test_role_route_declared_permissions(row, role):
    expected = BASELINE[row['route']]
    user = {'id': 'matrix:'+role, 'tenant_id': 'matrix', 'roles': [role], 'demo': False}
    assert row['permissions'] == expected['permissions']
    for permission, guard in row['guards'].items():
        if permission in PERMISSIONS[role]:
            assert guard(user) == user
        else:
            with pytest.raises(HTTPException) as error:
                guard(user)
            assert error.value.status_code == 403
