import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('marketplace_cron_install',Path(__file__).resolve().parents[1]/'scripts/install-marketplace-cron.py')
installer=importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def test_cron_install_preserves_other_jobs_and_is_idempotent():
    existing='MAILTO=""\n0 3 * * * /some/other/job\n'
    block=installer.START+'\n* * * * * application-tick\n'+installer.END+'\n'
    desired=installer.replace_block(existing,block)
    assert desired.startswith(existing)
    assert installer.replace_block(desired,block)==desired
    assert desired.count('application-tick')==1


def test_cron_install_rejects_broken_block_without_overwriting_other_jobs():
    with pytest.raises(RuntimeError):installer.replace_block(installer.START+'\nother-job\n','replacement')
