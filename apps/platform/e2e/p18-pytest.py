"""Reproduce the P18 offline pytest run with an explicitly owned basetemp."""
from pathlib import Path
import socket
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
assert any(value.startswith('--basetemp=/tmp/codex-P18-') for value in sys.argv[1:]), 'Own P18 basetemp required'


def forbidden(*args, **kwargs):
    raise AssertionError('P18 test run forbids network connections')


socket.socket.connect = forbidden
socket.create_connection = forbidden
import pytest

raise SystemExit(pytest.main(sys.argv[1:]))
