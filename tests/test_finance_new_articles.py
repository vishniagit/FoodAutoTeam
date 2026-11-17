"""New article names from linked workbooks: list with a suggestion, one task per
name, the task closes when a rule maps the name; own P&L articles via v3."""
from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login  # noqa: F401
from test_cash_article_rules import owner
from test_cash_ledger import URL
from apps.api.main import app
from apps.api.models import Task
from apps.api.opex_models import OpexEntry
from apps.api.services import finance_new_articles


def add(label, amount=10, key="a"):
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id="demo", day=date(2026, 10, 8), period=date(2026, 10, 1), amount=amount, account="manual",
            direction="out", kind="unclassified", category_code="", category=label, source_key=key * 64,
            source={"label": label}, created_by="synthetic"))
        db.commit()


def tasks(db):
    return list(db.scalars(select(Task).where(Task.source == finance_new_articles.KIND)))


def test_unknown_names_get_a_suggestion_and_one_task_that_closes_after_mapping(client):
    owner(client)
    add("Аренда склада Подольск", 1000, "a"); add("Аренда склада Подольск", 500, "b"); add("Непонятная статья", 7, "c")
    listed = client.get("/v3/finance/rules/unknown")
    assert listed.status_code == 200, listed.text
    items = {i["label"]: i for i in listed.json()["items"]}
    assert items["аренда склада подольск"]["count"] == 2 and items["аренда склада подольск"]["amount"] == "1500.00"
    assert items["аренда склада подольск"]["suggestion"]["category_code"] == "rent"
    assert items["непонятная статья"]["suggestion"] is None
    assert items["аренда склада подольск"]["display_label"] == "Аренда склада Подольск"
    with Session(app.state.engine) as db:
        user = {"tenant_id": "demo", "id": "private-article-owner", "roles": ["admin"], "demo": False}
        assert finance_new_articles.sync_tasks(db, user) == 2
        finance_new_articles.sync_tasks(db, user)  # idempotent: still one task per name
        db.commit()
        open_tasks = [t for t in tasks(db) if t.status not in ("done", "cancelled")]
        assert len(open_tasks) == 2 and all(t.role == "finance" for t in open_tasks)
        assert any("Аренда склада" in t.title or "аренда склада" in t.title for t in open_tasks)
    body = {"label": "аренда склада подольск", "direction": "out", "category_code": "rent", "kind": "opex", "version": 0}
    preview = client.post(URL + "/rules/label/preview", json=body).json()
    assert client.post(URL + "/rules/label", json={**body, "preview_hash": preview["preview_hash"]}).status_code == 200
    with Session(app.state.engine) as db:
        states = {t.object_ref.split(":", 2)[2]: t.status for t in tasks(db)}
        assert states["аренда склада подольск"] == "done" and states["непонятная статья"] not in ("done", "cancelled")
    assert [i["label"] for i in client.get("/v3/finance/rules/unknown").json()["items"]] == ["непонятная статья"]


def test_own_pnl_articles_catalog_via_v3(client):
    owner(client)
    created = client.post("/v3/pnl/articles", json={"name": "Аренда склада", "parent_code": "company_opex"})
    assert created.status_code == 200, created.text
    catalog = client.get("/v3/pnl/articles").json()
    assert [a["name"] for a in catalog["items"]] == ["Аренда склада"]
    assert any(p["code"] == "company_opex" for p in catalog["parents"])
    article = catalog["items"][0]
    renamed = client.patch("/v3/pnl/articles/" + article["id"], json={"version": article["version"], "name": "Склад", "active": True})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Склад"
    assert client.post("/v3/pnl/articles", json={"name": "X", "parent_code": "nope"}).status_code == 422


def test_month_own_articles_saved_and_shown_under_their_line(client):
    owner(client)
    article = client.post("/v3/pnl/articles", json={"name": "Аренда склада", "parent_code": "company_opex"}).json()
    screen = client.get("/v3/pnl", params={"months": "2026-10", "fresh": "true"})
    assert screen.status_code == 200, screen.text
    month = screen.json()["months"][0]
    body = {"version": month["version"], "source_hash": month["source_hash"],
            "items": [{"article_id": article["id"], "catalog_version": article["version"], "effect": "detail",
                       "amount": "1500.00", "source_note": "Договор аренды"}]}
    saved = client.put("/v3/pnl/2026-10/articles", json=body)
    assert saved.status_code == 200, saved.text
    rows = {r["code"]: r for r in saved.json()["rows"]}
    row = rows["custom:" + article["id"]]
    assert row["label"] == "Аренда склада" and row["parent_code"] == "company_opex" and row["amount"] == "1500.00"
    assert row["custom"]["effect"] == "detail" and row["contributing"] is False
    # Stale version is refused, nothing is overwritten silently.
    assert client.put("/v3/pnl/2026-10/articles", json=body).status_code == 409
