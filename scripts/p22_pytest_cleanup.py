"""Optional P22 pytest plugin: release each completed test's SQLite/temp data.

Use with: -p scripts.p22_pytest_cleanup --basetemp=/tmp/codex-P22-<run>
The guard prevents this helper from removing any shared or unrelated directory.
"""
from pathlib import Path
import shutil
import pytest


@pytest.fixture(autouse=True)
def release_p22_test_files(tmp_path, request):
    base = Path(request.config.option.basetemp or '').resolve()
    if not str(base).startswith('/tmp/codex-P22-') or not tmp_path.resolve().is_relative_to(base):
        raise pytest.UsageError('P22 cleanup requires a dedicated /tmp/codex-P22-* --basetemp')
    yield
    shutil.rmtree(tmp_path)
