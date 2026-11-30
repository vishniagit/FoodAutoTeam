import json

import pytest

from tools.blocks import check


def test_python_block_boundaries():
    blocks = json.loads(check.MAP.read_text())['blocks']
    paths = check.inventory()
    owners = check.ownership(blocks, paths)
    found = check.violations(blocks, owners, check.python_edges(paths))
    baseline = [tuple(row) for row in json.loads(check.BASELINE.read_text())['python']]
    assert len(baseline) == len(set(baseline)), 'Duplicate Python baseline entries'
    added, stale = check.difference(found, baseline)
    assert not (added or stale), f'New imports: {added}\nRemove from baseline: {stale}'


def test_block_map_rejects_unmapped_and_ambiguous_paths():
    blocks = {
        name: {'server': ['apps/api/' + pattern], 'frontend': [], 'tests': [],
               'public': [], 'depends_on': []}
        for name, pattern in [('one', '*.py'), ('two', 'a.py')]
    }
    with pytest.raises(ValueError, match='apps/api/a.py: one, two'):
        check.ownership(blocks, ['apps/api/a.py'])
    with pytest.raises(ValueError, match='apps/api/nested/b.py: no block'):
        check.ownership(blocks, ['apps/api/nested/b.py'])


def test_baseline_detects_both_new_and_removed_imports():
    old = ('a.py', 'b.py')
    new = ('c.py', 'd.py')
    assert check.difference([new], [old]) == ([new], [old])


def test_selection_runs_dependent_python_tests_and_only_owned_frontend_tests():
    blocks = {
        'first': {'depends_on': []},
        'second': {'depends_on': ['first']},
        'unrelated': {'depends_on': []},
    }
    owners = {
        'tests/test_first.py': 'first',
        'tests/unit/test_second.py': 'second',
        'tests/test_unrelated.py': 'unrelated',
        'tests/first_fixture.py': 'first',
        'apps/platform/src/first.test.ts': 'first',
        'apps/platform/src/second.test.tsx': 'second',
    }
    assert check.test_selection(blocks, owners, 'first') == {
        'blocks': ['first', 'second'],
        'pytest': ['tests/test_first.py', 'tests/unit/test_second.py'],
        'vitest': ['src/first.test.ts'],
    }
