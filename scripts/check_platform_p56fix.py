"""Compare direct and durable expense responses and time warm HTTP reads.

Only the local stand is accepted. Snapshot/audit bookkeeping is the only write;
all direct calculations run in read-only transactions. No marketplace clients.
P56FIX_STAND_DATABASE_URL and P56FIX_STAND_PASSWORD must be provided privately.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sys
from time import perf_counter, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from apps.api import main  # noqa: F401 — register metadata
from apps.api.domains.platform_v3.ops_schemas import Structure
from apps.api.local_account_models import LocalAccount
from apps.api.services import expense_structure, platform_snapshots as snapshots, pnl


def main_check():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    url = make_url(os.environ['P56FIX_STAND_DATABASE_URL'])
    assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
    original_connect = socket.socket.connect

    def local_only(sock, address):
        if isinstance(address, tuple) and address[0] not in {'127.0.0.1', '::1'}:
            raise AssertionError('P56fix forbids external network')
        return original_connect(sock, address)

    socket.socket.connect = local_only
    engine = create_engine(url)
    results = []
    origin = 'http://127.0.0.1:13112'
    try:
        with Session(engine) as db:
            db.execute(text('SET TRANSACTION READ ONLY'))
            account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
            user = snapshots.current_actor(db, 'local:'+account.id, account.tenant_id)
        with httpx.Client(base_url=origin, timeout=120) as client:
            login = client.post('/api/auth/local/login', headers={'Origin': origin}, json={
                'login': 'stand-head', 'password': os.environ['P56FIX_STAND_PASSWORD']})
            assert login.status_code == 200
            for month in ['2026-09', '2026-10', '2026-11']:
                with Session(engine) as db:
                    db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
                    started = perf_counter()
                    direct = expense_structure.report(db, user, *pnl.month_dates(month))
                    cold = (perf_counter()-started)*1000
                    expected = JSONResponse(jsonable_encoder(Structure.model_validate(direct))).body
                # The same claim/ACL/audit path used by the standalone worker.
                pk = snapshots.enqueue(engine, user, 'expense_structure', {'month': month})
                # Respect an existing retry/active lease; never reset another
                # worker's lock or restart its unit during acceptance.
                deadline = perf_counter()+60
                while not snapshots.refresh(engine, pk):
                    assert perf_counter() < deadline, 'Snapshot lease remained busy for 60 seconds'
                    sleep(0.1)
                times = []
                for _ in range(10):
                    started = perf_counter()
                    response = client.get('/api/v3/finance/structure', params={'period': month})
                    times.append((perf_counter()-started)*1000)
                    assert response.status_code == 200 and response.content == expected
                results.append({'month': month, 'direct_cold_calculation_ms': cold, 'warm_http_ms': times,
                                'warm_max_ms': max(times), 'byte_identical': True,
                                'response_sha256': sha256(expected).hexdigest(), 'response_bytes': len(expected)})
            client.post('/api/auth/logout', headers={'Origin': origin})
        args.output.write_text(json.dumps({'database': '127.0.0.1:5441/slimteam_stand',
                                          'external_requests': 0, 'months': results}, indent=2)+'\n')
        assert all(r['warm_max_ms'] < 300 for r in results), 'Warm HTTP budget exceeded'
        print('Three months byte-identical; all warm HTTP reads <300 ms; external requests=0')
    finally:
        engine.dispose()
        socket.socket.connect = original_connect


if __name__ == '__main__':
    main_check()
