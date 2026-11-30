"""Machine-readable pytest results for the nightly runner."""
from collections import defaultdict
import json
from pathlib import Path


def pytest_addoption(parser):
    parser.addoption('--nightly-result', type=Path, help='Write nightly collection and test results as JSON lines')


def pytest_configure(config):
    if (path := config.getoption('--nightly-result')) is not None:
        config.pluginmanager.register(NightlyResult(path))


class NightlyResult:
    def __init__(self, path):
        self.path = path
        self.file_seconds = defaultdict(float)
        self.outcomes = defaultdict(int)

    def write(self, entry):
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(entry, ensure_ascii=False) + '\n')

    def pytest_collection_finish(self, session):
        if session.config.option.collectonly:
            files = sorted({item.path.relative_to(session.config.rootpath).as_posix()
                            for item in session.items})
            self.write({'files': files, 'test_count': len(session.items)})

    def pytest_collectreport(self, report):
        if report.failed:
            self.failure(report, 'collection')

    def pytest_runtest_logreport(self, report):
        self.file_seconds[report.location[0]] += report.duration
        if report.when == 'call' or not report.passed:
            self.outcomes[report.outcome] += 1
        if report.failed:
            self.failure(report, report.when)

    def failure(self, report, phase):
        crash = getattr(report.longrepr, 'reprcrash', None)
        message = crash.message if crash else report.longreprtext
        first = next((line.strip() for line in message.splitlines() if line.strip()), 'Ошибка без сообщения.')
        self.write({'failure': {'id': report.nodeid, 'phase': phase, 'error': first}})

    def pytest_sessionfinish(self):
        if self.file_seconds:
            self.write({'file_seconds': dict(self.file_seconds), 'outcomes': dict(self.outcomes)})
