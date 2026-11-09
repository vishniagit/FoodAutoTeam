import pytest
pytest.importorskip('fcntl', reason='Publication runs on the POSIX server')
from scripts.publish_web import publication_lock,handoff_lock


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


def test_handoff_blocks_activation_reader_and_releases_after_failure(tmp_path):
    import fcntl
    with pytest.raises(ValueError):
        with handoff_lock(tmp_path):
            with (tmp_path/'web-handoff.lock').open() as reader:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(reader,fcntl.LOCK_SH|fcntl.LOCK_NB)
            raise ValueError('Synthetic handoff failure')
    with (tmp_path/'web-handoff.lock').open() as reader:
        fcntl.flock(reader,fcntl.LOCK_SH|fcntl.LOCK_NB)


def test_handoff_does_not_follow_a_replaced_lock_file(tmp_path):
    other=tmp_path/'other';other.write_text('preserve')
    (tmp_path/'web-handoff.lock').symlink_to(other)
    with pytest.raises(OSError):
        with handoff_lock(tmp_path): pytest.fail('A symlink handoff lock was followed')
    assert other.read_text()=='preserve'
