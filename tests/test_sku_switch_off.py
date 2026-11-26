"""SKU switch-off: «Пауза» with a reason and return date, «Выведен», history,
bulk change, candidates, and operational work ignoring switched-off products."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import SKU, Audit, SkuStatusEvent, Task, now
from apps.api.services import sku_lifecycle
from apps.api.security import actor
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


def status(client, ids, value, **extra):
    return client.post("/v3/products/catalog/status", json={"ids": ids, "status": value, **extra})


def test_pause_needs_a_reason_and_records_history(client, populated, engine):
    assert status(client, ["sku"], "paused").status_code == 422
    assert status(client, ["sku"], "paused", reason="other").status_code == 422
    back = (sku_lifecycle.today() + timedelta(days=30)).isoformat()
    r = status(client, ["sku", "empty"], "paused", reason="season", note="летом", resume_on=back)
    assert r.status_code == 200, r.text
    assert r.json()["changed"] == 2
    with Session(engine) as db:
        sku = db.get(SKU, "sku")
        assert (sku.status, sku.status_reason, sku.status_note, sku.resume_on.isoformat()) == ("paused", "season", "летом", back)
        assert db.scalar(select(Audit).where(Audit.action == "catalog.paused"))
    history = client.get("/v3/products/catalog/items/sku/status-history").json()
    assert history["current"]["label"] == "Пауза" and history["items"][0]["reason_label"] == "Сезонность"
    # Switching back returns the product to its previous working status and clears the reason.
    r = status(client, ["sku"], "active")
    assert r.json()["items"][0]["status"] == "active"
    with Session(engine) as db:
        sku = db.get(SKU, "sku")
        assert sku.status_reason is None and sku.resume_on is None
        assert db.scalar(select(SkuStatusEvent).where(SkuStatusEvent.sku_id == "sku", SkuStatusEvent.to_status == "active"))


def test_archive_returns_as_draft_and_other_tenant_is_invisible(client, populated):
    assert status(client, ["sku"], "archived", reason="discontinued").json()["items"][0]["status"] == "archived"
    assert status(client, ["sku"], "active").json()["items"][0]["status"] == "draft"
    assert status(client, ["secret"], "paused", reason="season").status_code == 404


def test_return_date_rules(client, populated):
    past = (sku_lifecycle.today() - timedelta(days=1)).isoformat()
    assert status(client, ["sku"], "paused", reason="season", resume_on=past).status_code == 422
    future = (sku_lifecycle.today() + timedelta(days=1)).isoformat()
    assert status(client, ["sku"], "archived", reason="discontinued", resume_on=future).status_code == 422


def test_listing_filters_and_reason_fields(client, populated):
    status(client, ["empty"], "paused", reason="no_supply")
    off = client.get("/v3/products", params={"status": "off"})
    assert off.status_code == 200, off.text
    items = off.json()["items"]
    assert [i["id"] for i in items] == ["empty"] and items[0]["status_reason"] == "no_supply"
    assert "empty" not in [i["id"] for i in client.get("/v3/products").json()["items"]]


def test_switch_off_cancels_automatic_tasks_and_hides_problems(client, populated, engine):
    from apps.api.services import tasks_v2
    with Session(engine) as db:
        db.add(Task(id="auto", tenant_id="pa1", title="Нет на площадке", role="logistician", source="v2.s2", status="open", object_ref="sku"))
        db.commit()
        assert "sku" in tasks_v2.problems(db, user())
    status(client, ["sku"], "paused", reason="card_rework")
    with Session(engine) as db:
        assert db.get(Task, "auto").status == "cancelled"
        assert db.get(Task, "task").status == "open"  # set by hand: stays
        assert "sku" not in tasks_v2.problems(db, user())


def test_candidates_list_idle_products_and_due_pauses(client, populated, engine):
    data = client.get("/v3/products/catalog/switch-off-candidates").json()
    assert "empty" in [i["id"] for i in data["idle"]]
    with Session(engine) as db:
        sku = db.get(SKU, "sku")
        sku.status, sku.status_reason, sku.resume_on = "paused", "season", sku_lifecycle.today()
        db.commit()
    data = client.get("/v3/products/catalog/switch-off-candidates").json()
    assert [i["id"] for i in data["resume_due"]] == ["sku"]


def test_reasons_catalog(client, populated):
    body = client.get("/v3/products/catalog/status-reasons").json()
    assert any(r["id"] == "discontinued" and r["label"] == "Выведен из ассортимента" for r in body["reasons"])


def test_extended_pause_returns_draft_as_draft(client, populated, engine):
    with Session(engine) as db:
        db.get(SKU, "empty").status = "draft"; db.commit()
    first = (sku_lifecycle.today() + timedelta(days=10)).isoformat()
    later = (sku_lifecycle.today() + timedelta(days=40)).isoformat()
    assert status(client, ["empty"], "paused", reason="season", resume_on=first).json()["changed"] == 1
    assert status(client, ["empty"], "paused", reason="season", resume_on=later, note="продлили").json()["changed"] == 1
    assert status(client, ["empty"], "active").json()["items"][0]["status"] == "draft"


def test_switch_off_works_for_a_person_with_a_sealed_access_context(client, populated, engine):
    """XF3: in production every request carries a sealed access context bound to the
    person's roles. The automatic-task sweep must not reuse it with other roles: before
    the fix every switch-off answered 403 «Проверенный контекст доступа недоступен»."""
    from apps.api.services.access_policy import calculate
    from apps.api.services.access_scope_guard import bind_effective_actor
    with Session(engine) as db:
        db.add(Task(id="auto2", tenant_id="pa1", title="Нет на площадке", role="logistician", source="v2.s2", status="open", object_ref="sku"))
        db.commit()
    person = user("admin")
    sealed = bind_effective_actor(person, calculate(person, {"brands": {"mode": "all"}, "categories": {"mode": "all"}}, 1))
    client.app.dependency_overrides[actor] = lambda: sealed
    r = status(client, ["sku"], "paused", reason="season")
    assert r.status_code == 200, r.text
    with Session(engine) as db:
        assert db.get(Task, "auto2").status == "cancelled"
