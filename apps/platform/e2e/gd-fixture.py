"""Isolated SQLite stand for the instruction flows and screenshots."""
from datetime import timedelta
import os
from pathlib import Path
import socket
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
work = Path(os.environ["TMPDIR"]).resolve()
if work.parent != Path("/tmp") or not work.name.startswith(("codex-GD-browser-", "codex-R48-browser-")):
    raise SystemExit("Run the GD stand with e2e/gd-run.sh")

os.environ.update(
    DATABASE_URL=f"sqlite:///{work}/gd.sqlite",
    WEB_ORIGIN="http://127.0.0.1:13284",
    PLATFORM_MODE="true",
    LOCAL_AUTH_ENABLED="true",
    COOKIE_SECURE="false",
    DEMO_MODE="false",
    AI_PROVIDER="none",
    TELEGRAM_REPORT_MENU_ENABLED="false",
    AUTOPILOT_LIVE_WRITES="false",
    AUTOPILOT_LIVE_KINDS="",
    PLATFORM_PRODUCT_SNAPSHOT_WORKER_ENABLED="false",
)


def deny_network(*args, **kwargs):
    raise AssertionError("GD fixture cannot open outgoing connections")


socket.socket.connect = deny_network
socket.create_connection = deny_network

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.ai_job_models import AIJob
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceOffer
from apps.api.models import SKU, Task, TaskApproval, now
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services import block_ai
from apps.api.services.catalog_matrix_workbook import workbook_format, write_book
from apps.api.services.product_policy_defaults import initialize
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import Employee, PurchaseOrder, Supplier
from apps.api.workspace_v2_models import WorkspaceProductDetail
from tests.ms8_fixture import TENANT, seed
import uvicorn


def prepare():
    engine = create_engine(os.environ["DATABASE_URL"])
    migrate(engine)
    with Session(engine) as db:
        seed(db, fix1=True)
        password = hash_password("gd-local-fixture-only")
        for name, role in (("head", "head"), ("manager", "marketplace_manager"), ("designer", "designer")):
            identity = "gd-" + name
            subject = "local:" + identity
            db.add(LocalAccount(id=identity, tenant_id=TENANT, login=identity, roles=[role], password_hash=password))
            db.add(Employee(id=identity, tenant_id=TENANT, subject=subject, name="Учебный сотрудник · " + name, roles=[role]))
            db.add(PlatformUserPrefs(tenant_id=TENANT, subject=subject, prefs={
                "theme": "light",
                "reduced_motion": True,
                "onboarding": {"dismissed": True},
                "help_progress": {
                    f"{screen}-v{version}": "skipped"
                    for screen in ("shell", "home", "tasks", "products", "sales", "finance", "supply",
                                   "new-products", "team", "tables", "reports", "factory", "editor",
                                   "feedback", "autopilot", "settings", "insights")
                    for version in (1, 2)
                },
            }))
        head = {"tenant_id": TENANT, "id": "local:gd-head", "roles": ["head"]}
        context = block_ai.save(db, head, block_ai.Context(
            block_id="gd-fixture-block", title="Учебный отчёт", period="Ноябрь 2026",
            values={"Продано, шт.": 24},
        ))
        db.add(AIJob(id="gd-answer", tenant_id=TENANT, task_code="block_explain", subject_type="block",
                     subject_id=context["id"], requested_by="local:gd-head", roles=["head"],
                     idempotency_key="gd-done", status="done", finished_at=now() - timedelta(minutes=8),
                     result={"summary": "Учебное объяснение сохранено.", "drivers": [],
                             "next_steps": ["Сверьте исходные данные."], "caveats": []}))
        db.add(Task(id="gd-task", tenant_id=TENANT, title="Сверить поставку арахиса", role="head",
                    source="manual", assignee_id="gd-head", due_at=now() - timedelta(days=1),
                    approval_state="in_review"))
        db.add(TaskApproval(id="gd-approval", tenant_id=TENANT, task_id="gd-task", round_no=1,
                            step_order=1, approver_role="head", label="Проверка поставки",
                            requested_by="local:gd-manager", requested_role="marketplace_manager", status="pending"))
        db.add(SKU(id="gd-bundle", tenant_id=TENANT, code="GD-BUNDLE", name="Учебный набор",
                   category="Снеки", price=900, status="active", stock=5, cost=350))
        db.add(WorkspaceProductDetail(tenant_id=TENANT, sku_id="gd-bundle", is_bundle=True))
        db.add(SKU(id="gd-paused", tenant_id=TENANT, code="GD-PAUSED", name="Учебный товар на паузе",
                   category="Снеки", price=900, status="paused", stock=2, cost=350, status_reason="season"))
        initialize(db, db.get(SKU, "gd-bundle"))
        db.add(MarketplaceOffer(id="gd-unlinked", tenant_id=TENANT, account_id="wb", external_sku="901",
                                article="GD-LINK", name="Учебная карточка арахиса", packaging="product"))
        db.add(Supplier(id="gd-supplier", tenant_id=TENANT, name="Учебный поставщик", country="Россия",
                        language="Русский", lead_days=7, moq=12, pack_size=6, status="active"))
        db.add(PurchaseOrder(id="gd-order", tenant_id=TENANT, supplier_id="gd-supplier", sku_id="issues",
                             quantity=120, unit_cost=100, expected_on=(now()+timedelta(days=7)).date(), status="approved"))
        db.commit()
    engine.dispose()
    (work / "matrix.xlsx").write_bytes(write_book(
        [dict(code="ISSUES", sku_id="issues", status="Выведен", name="Арахис с замечаниями")], [], [],
    ))
    (work / "import.csv").write_text("Код;Название\nGD-CSV;Учебный товар\n", encoding="utf-8")
    (work / "renamed-matrix.xlsx").write_bytes(write_book(
        [dict(code="ISSUES", sku_id="issues", status="Выведен", name="Арахис с замечаниями")], [], [],
        settings=workbook_format({"headers": {"main": {"status": {"export": "Статус товара"}}}}),
    ))


if not (work / "gd.sqlite").exists():
    prepare()
uvicorn.run(app, host="127.0.0.1", port=13285, access_log=False, timeout_graceful_shutdown=3)
