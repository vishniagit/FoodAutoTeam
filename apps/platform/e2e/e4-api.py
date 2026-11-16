"""E4 acceptance on disposable synthetic SQLite; no external services or shared DB."""
import asyncio
import os
import socket
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
base = Path(os.environ["TMPDIR"]).resolve()
assert str(base).startswith("/tmp/codex-E4-")
base.mkdir(parents=True, exist_ok=True)
os.environ.update(
    DATABASE_URL="sqlite:///" + str(base / "fixture.db"),
    DEMO_MODE="false", AUTO_MIGRATE="false", COOKIE_SECURE="false",
    AUTOPILOT_LIVE_WRITES="false", AUTOPILOT_LIVE_KINDS="",
    TELEGRAM_REPORT_MENU_ENABLED="false",
)


def blocked(*_args, **_kwargs):
    raise AssertionError("E4 fixture prohibits outbound connections")


socket.socket.connect = blocked
socket.create_connection = blocked

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.main import app as full_app  # noqa: F401 -- all models
from apps.api.database import migrate
from apps.api.domains.platform_v3 import router
from apps.api.models import OIDCSession, SKU, Task, now
from apps.api.mp_action_models import MPAction
from apps.api.security import actor
from apps.api.services import platform_snapshots
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from test_platform_api_core import populated
from tests.mp_actions.samples import payload

engine = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False})
migrate(engine)
populated.__wrapped__(engine)
ROLES = {"person": "head", "manager": "marketplace_manager", "designer": "designer"}


def user(subject):
    return {"id": subject, "roles": [ROLES[subject]], "tenant_id": "pa1", "demo": False}


from apps.api.workspace_v2_models import WorkspaceProductDetail
from apps.api.services import platform_editor
from apps.api.domains.platform_v3.editor_schemas import SaveProject
from test_platform_editor import DOC, png

with Session(engine) as db:
    db.get(Employee, "employee").roles = ["head"]
    db.get(Employee, "employee").name = "Анна Смирнова"
    for subject in ("manager", "designer"):
        db.add(Employee(id="e4-" + subject, tenant_id="pa1", subject=subject,
                        name="Мария Иванова" if subject == "designer" else "Иван Петров", roles=[ROLES[subject]]))
    for action in db.scalars(select(MPAction)): db.delete(action)
    for index in range(105):
        identity = f"e4-sku-{index:03}"
        db.add(SKU(id=identity, tenant_id="pa1", code=f"GR-{index:03}", name=f"Гранола с миндалём {index + 1}",
            category="Еда", stock=0, price=100, cost=20, status="active"))
        body = payload("wb", "card_update")
        body["sku_id"] = identity
        body["factory"] = {"sku_id": identity}
        db.add(MPAction(id=f"e4-action-{index:03}", tenant_id="pa1", provider="wb" if index % 2 else "ozon",
            kind="card_update", subject=identity, payload=body, preview={"before": body["before"], "after": {"card":body["card"]},
            "validation_errors": ["Заполните состав", "Уточните массу", "Проверьте категорию"] if index % 3 == 0 else [], "validation_warnings": []},
            request={}, response={}, status="draft", created_by="person"))
        db.add(WorkspaceProductDetail(tenant_id="pa1", sku_id=identity, photo_url=f"/api/e4-photo/{index}"))
    for index,subject in enumerate(ROLES):
        db.add(Task(id="e4-task-"+subject,tenant_id="pa1",title="Проверить карточку",role=ROLES[subject],
            source="v2.content",object_ref=f"mp_action:e4-action-{index:03}",
            assignee_id="employee" if subject=="person" else "e4-"+subject,due_at=now()+timedelta(days=2)))
    db.commit()
    for index in range(25):
        identity = f"e4-sku-{index:03}"
        project = platform_editor.save(db, user("person"), SaveProject(sku_id=identity, title=f"Главное фото · Гранола {index+1}",
            document=DOC, preview=png()))
    db.commit()

platform_snapshots.current_actor = lambda _db, subject, _tenant: user(subject)


@asynccontextmanager
async def lifespan(_app):
    yield
    engine.dispose()


app = FastAPI(lifespan=lifespan)
app.state.engine = engine
app.state.request_limiter = RequestLimiter(config_from_env({}))
app.state.request_metrics = RequestMetrics()


def identity(request: Request):
    subject = request.cookies.get("e4-user")
    if subject not in ROLES:
        raise HTTPException(401, "Войдите")
    return user(subject)


app.dependency_overrides[actor] = identity


class Login(BaseModel):
    login: str
    password: str


@app.post("/auth/local/login")
def login(body: Login, response: Response):
    subject = {"stand-head": "person", "stand-manager": "manager", "stand-designer": "designer"}.get(body.login)
    if subject is None or body.password != "fixture-only":
        raise HTTPException(401)
    token = "e4-fixture-" + subject
    with Session(engine) as db:
        digest = sha256(token.encode()).hexdigest()
        if db.get(OIDCSession, digest) is None:
            db.add(OIDCSession(token_hash=digest, subject=subject, roles=[ROLES[subject]],
                               tenant_id="pa1", expires_at=now() + timedelta(hours=3)))
        db.commit()
    response.set_cookie("slim_session", token, httponly=True, samesite="strict")
    response.set_cookie("e4-user", subject, httponly=True, samesite="strict")
    return {"ok": True}


@app.get("/e4-photo/{index}")
def photo(index: int):
    # Local vector fixture: a schematic product pack, never a marketplace image.
    return Response(f'''<svg xmlns="http://www.w3.org/2000/svg" width="300" height="320" viewBox="0 0 300 320">
      <rect width="300" height="320" fill="%23edf3eb"/>
      <rect x="76" y="28" width="148" height="266" rx="12" fill="tan"/>
      <rect x="88" y="76" width="124" height="142" rx="8" fill="white"/>
      <text x="150" y="112" text-anchor="middle" font-family="sans-serif" font-size="16" fill="darkgreen">SLIMTEAM</text>
      <text x="150" y="146" text-anchor="middle" font-family="sans-serif" font-size="18">ГРАНОЛА</text>
      <circle cx="150" cy="184" r="20" fill="peru"/>
      <text x="150" y="256" text-anchor="middle" font-family="sans-serif" font-size="14">GR-{index:03}</text>
    </svg>'''.replace('%23','#'),media_type="image/svg+xml")


@app.get("/notifications/inbox/summary")
def summary():
    return {"unread": 0, "total": 0}


@app.get('/v3/events')
async def events():
    async def stream():
        yield 'event: ready\ndata: {}\n\n'
        while True:
            yield ': E4 offline fixture\n\n'
            await asyncio.sleep(10)
    return StreamingResponse(stream(), media_type='text/event-stream')


app.include_router(router)

import uvicorn

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=13173, access_log=False,
                                       timeout_graceful_shutdown=3))


def watch():
    while not (base / "stop-api").exists():
        time.sleep(0.2)
    server.should_exit = True


threading.Thread(target=watch, daemon=True).start()
server.run()
