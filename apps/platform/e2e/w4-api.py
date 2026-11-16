"""W4 acceptance on disposable synthetic SQLite; no external services or shared DB."""
import os
import socket
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
base = Path(os.environ["TMPDIR"]).resolve()
assert str(base).startswith("/tmp/codex-W4-")
base.mkdir(parents=True, exist_ok=True)
os.environ.update(
    DATABASE_URL="sqlite:///" + str(base / "fixture.db"),
    DEMO_MODE="false", AUTO_MIGRATE="false", COOKIE_SECURE="false",
    AUTOPILOT_LIVE_WRITES="false", AUTOPILOT_LIVE_KINDS="",
    TELEGRAM_REPORT_MENU_ENABLED="false",
)


def blocked(*_args, **_kwargs):
    raise AssertionError("W4 fixture prohibits outbound connections")


socket.socket.connect = blocked
socket.create_connection = blocked

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.main import app as full_app  # noqa: F401 -- all models
from apps.api.database import migrate
from apps.api.domains.platform_v3 import router
from apps.api.models import OIDCSession, SKU, Task, now
from apps.api.mp_action_models import MPAction
from apps.api.opex_models import CashCategory, OpexEntry
from apps.api.pnl_models import PnlMonth, PnlRevision
from apps.api.security import actor
from apps.api.services import fulfillment, platform_snapshots, pnl
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.warehouse_stock_models import WarehouseStockRow, WarehouseStockSnapshot
from apps.api.workspace_models import Employee
from test_platform_api_core import populated
from test_f1b_fulfillment import document
from tests.mp_actions.samples import payload

engine = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False})
migrate(engine)
populated.__wrapped__(engine)
ROLES = {"person": "head", "manager": "marketplace_manager", "designer": "designer"}


def user(subject):
    return {"id": subject, "roles": [ROLES[subject]], "tenant_id": "pa1", "demo": False}


with Session(engine) as db:
    db.get(Employee, "employee").roles = ["head"]
    db.get(Employee, "employee").name = "Руководитель W4"
    for subject in ("manager", "designer"):
        db.add(Employee(id="w4-" + subject, tenant_id="pa1", subject=subject,
                        name="Сотрудник W4 " + subject, roles=[ROLES[subject]]))
    for index in range(3):
        db.add(Task(id=f"w4-task-{index}", tenant_id="pa1", title=f"Проверка карточки W4 {index + 1}",
                    role="head", assignee_id="employee", status="in_progress", due_at=now() - timedelta(days=2)))
    db.add(CashCategory(tenant_id="pa1", code="rent", name="Аренда", kind="opex", direction="both", pnl_code="company_opex"))
    for direction, amount in (("out", "123.45"), ("in", "15.01")):
        db.add(OpexEntry(tenant_id="pa1", day=date(2026, 10, 15), period=date(2026, 10, 1),
                         amount=Decimal(amount), direction=direction, kind="opex", category="Аренда",
                         category_code="rent", account="manual", counterparty="Проверка W4", created_by="person"))
    for action in db.scalars(select(MPAction)):
        db.delete(action)
    body = payload("wb", "card_update")
    body["sku_id"] = "sku"
    body["card"]["title"] = "Новое название W4"
    db.add(MPAction(id="w4-action", tenant_id="pa1", provider="wb", kind="card_update", subject="sku",
                    payload=body, preview={"before": body["before"], "after": {"card": body["card"]},
                                          "validation_errors": [], "validation_warnings": []},
                    request={}, response={}, status="draft", created_by="person"))
    for code in ("A100", "B100"):
        db.add(SKU(tenant_id="pa1", code=code, name="Набор W4 " + code, category="Еда", stock=0, price=100, cost=20, status="active"))
    snapshot = WarehouseStockSnapshot(tenant_id="pa1", as_of=now().date(), source="W4",
                                      payload_hash="w4", row_count=3, total=11673, author="fixture")
    db.add(snapshot)
    db.flush()
    for code, quantity in (("CAN", 11646), ("A100", 7), ("MAYBE", 20)):
        db.add(WarehouseStockRow(tenant_id="pa1", snapshot_id=snapshot.id, warehouse="Фулфилмент",
                                code=code, name=code, quantity=quantity))
    db.flush()
    fulfillment.apply_file(db, "pa1", document(), apply=True)
    db.commit()
    report = pnl.report(db, user("person"), "2026-09")
    book = db.scalar(select(PnlMonth).where(PnlMonth.tenant_id == "pa1", PnlMonth.month == date(2026, 9, 1)))
    if book is None:
        book = PnlMonth(tenant_id="pa1", month=date(2026, 9, 1))
        db.add(book)
    book.status = "closed"
    book.settings = report["settings"]
    book.closed_snapshot = report
    db.flush()
    db.add(PnlRevision(tenant_id="pa1", month_id=book.id, version=1, action="close",
                       reason="Закрытый период W4", snapshot=report, fingerprint=pnl.digest(report),
                       created_by="person"))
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
    subject = request.cookies.get("w4-user")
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
    token = "w4-fixture-" + subject
    with Session(engine) as db:
        digest = sha256(token.encode()).hexdigest()
        if db.get(OIDCSession, digest) is None:
            db.add(OIDCSession(token_hash=digest, subject=subject, roles=[ROLES[subject]],
                               tenant_id="pa1", expires_at=now() + timedelta(hours=3)))
        db.commit()
    response.set_cookie("slim_session", token, httponly=True, samesite="strict")
    response.set_cookie("w4-user", subject, httponly=True, samesite="strict")
    return {"ok": True}


@app.get("/notifications/inbox/summary")
def summary():
    return {"unread": 0, "total": 0}


app.include_router(router)

import uvicorn

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=13163, access_log=False,
                                       timeout_graceful_shutdown=3))


def watch():
    while not (base / "stop-api").exists():
        time.sleep(0.2)
    server.should_exit = True


threading.Thread(target=watch, daemon=True).start()
server.run()
