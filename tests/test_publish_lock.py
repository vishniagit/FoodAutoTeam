import pytest
pytest.importorskip('fcntl', reason='Publication runs on the POSIX server')
from scripts.publish_web import publication_lock


def test_concurrent_publication_is_refused_and_releases_lock_after_failure(tmp_path):
    with pytest.raises(ValueError):
        with publication_lock(tmp_path):
            with pytest.raises(RuntimeError,match='Другая публикация'):
                with publication_lock(tmp_path):
                    pytest.fail('A second release entered the critical section')
            raise ValueError('Synthetic release failure')
    with publication_lock(tmp_path):
        assert (tmp_path/'publication.lock').is_file()


def test_lock_does_not_follow_a_replaced_lock_file(tmp_path):
    other=tmp_path/'other';other.write_text('preserve')
    (tmp_path/'publication.lock').symlink_to(other)
    with pytest.raises(OSError):
        with publication_lock(tmp_path): pytest.fail('A symlink lock was followed')
    assert other.read_text()=='preserve'
