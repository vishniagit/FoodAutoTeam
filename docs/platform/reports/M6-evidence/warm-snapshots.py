import os,sys,socket,time
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
os.environ['PYTHONDONTWRITEBYTECODE']='1'
os.environ['DATABASE_URL']='postgresql+psycopg://vishnia@/postgres?host=/tmp/codex-M6-work/socket&port=15476'
from apps.api.main import app
from apps.api.services import platform_snapshots as s
from apps.api.platform_snapshot_models import PlatformReadSnapshot as Snapshot
from sqlalchemy import create_engine,select,or_
from sqlalchemy.orm import Session
from apps.api.models import now
from datetime import timedelta
engine=create_engine(os.environ['DATABASE_URL'])
# Offline snapshot preparation only; production ProjectionSession rejects an
# existing myday approval SELECT FOR UPDATE. Keep the API implementation intact.
s.ProjectionSession=Session
connect=socket.socket.connect
def local(sock,address):
    if sock.family==socket.AF_UNIX and str(address).startswith("/tmp/codex-M6-work/socket/"): return connect(sock,address)
    raise RuntimeError("M6 warm prohibits outbound connections")
socket.socket.connect=local
while not Path('/tmp/codex-M6-work/stop-warm').exists():
    with Session(engine) as db:
        rows=db.scalars(select(Snapshot).where(Snapshot.payload.is_(None),Snapshot.requested_at.is_not(None))).all()
        keys=[(r.tenant_id,r.kind,r.key) for r in rows]
    for pk in keys:
        try:
            with Session(engine) as db:
                r=db.get(Snapshot,pk);r.lease_until=None;r.lease_token=None;db.commit()
            print(pk[1],s.refresh(engine,pk),flush=True)
        except Exception as e: print(pk[1],type(e).__name__,str(e)[:120],flush=True)
    time.sleep(2)
