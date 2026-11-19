from apps.api.domains.workspace_v2 import ACCESS_AREAS
from apps.api.services import role_policies


def test_every_role_permission_outside_areas_has_a_label():
    # Settings -> Roles fails with 500 when a package adds a permission code without a label.
    areas = {key + '.' + kind for key, _ in ACCESS_AREAS for kind in ('read', 'write')}
    assert sorted((role_policies.pure.CODES - areas) - role_policies.EXTRA_LABELS.keys()) == []
