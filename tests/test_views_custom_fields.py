"""Release 9: saved views (personal/shared) and custom fields with typed, versioned values."""
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit
from apps.api.security import actor
from apps.api.main import app
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


def as_role(role, identity="person"):
    app.dependency_overrides[actor] = lambda: user(role, identity=identity)


def test_personal_and_shared_views(client, populated):
    as_role("marketplace_manager", "m1")
    mine = client.post("/v3/views", json={"registry": "products", "name": "Мои WB", "state": {"provider": "wb", "columns": ["revenue"]}})
    assert mine.status_code == 201, mine.text
    assert client.post("/v3/views", json={"registry": "products", "name": "Общий", "shared": True}).status_code == 403
    as_role("head", "h1")
    shared = client.post("/v3/views", json={"registry": "products", "name": "Общий", "shared": True, "state": {"status": "active"}})
    assert shared.status_code == 201, shared.text
    # Another person's personal view is not listed.
    assert [v["name"] for v in client.get("/v3/views", params={"registry": "products"}).json()["items"]] == ["Общий"]
    as_role("marketplace_manager", "m1")
    names = [v["name"] for v in client.get("/v3/views", params={"registry": "products"}).json()["items"]]
    assert names == ["Общий", "Мои WB"]
    shared_view = client.get("/v3/views", params={"registry": "products"}).json()["items"][0]
    assert shared_view["can_edit"] is False
    assert client.patch("/v3/views/" + shared_view["id"], json={"version": 1, "name": "x"}).status_code == 403
    view = mine.json()
    renamed = client.patch("/v3/views/" + view["id"], json={"version": 1, "name": "WB активные", "state": {"provider": "wb"}})
    assert renamed.status_code == 200 and renamed.json()["version"] == 2
    assert client.patch("/v3/views/" + view["id"], json={"version": 1, "name": "stale"}).status_code == 409
    assert client.delete("/v3/views/" + view["id"], params={"version": 2}).status_code == 200
    assert client.post("/v3/views", json={"registry": "nope", "name": "x"}).status_code == 422
    assert client.post("/v3/views", json={"registry": "expenses", "name": "x"}).status_code == 403  # no finance.read


def test_custom_fields_types_versions_and_audit(client, populated, engine):
    as_role("marketplace_manager")
    assert client.post("/v3/custom-fields", json={"entity": "product", "label": "Сезон", "type": "select", "options": ["Зима"]}).status_code == 403
    as_role("head")
    season = client.post("/v3/custom-fields", json={"entity": "product", "label": "Сезон", "type": "select", "options": ["Зима", "Лето", "Зима"]})
    assert season.status_code == 201, season.text
    assert season.json()["options"] == ["Зима", "Лето"]
    weight = client.post("/v3/custom-fields", json={"entity": "product", "label": "Вес нетто, г", "type": "number"}).json()
    link = client.post("/v3/custom-fields", json={"entity": "product", "label": "Карточка конкурента", "type": "url"}).json()
    assert client.post("/v3/custom-fields", json={"entity": "product", "label": "сезон", "type": "text"}).status_code == 422
    assert client.post("/v3/custom-fields", json={"entity": "product", "label": "Пусто", "type": "select"}).status_code == 422
    s_key, w_key, l_key = season.json()["key"], weight["key"], link["key"]
    saved = client.put("/v3/custom-fields/values/product/sku", json={"values": {s_key: "Зима", w_key: "250,5", l_key: "https://example.org/x"}})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body[s_key]["value"] == "Зима" and body[w_key]["value"] == "250.5" and body[w_key]["version"] == 1
    assert client.put("/v3/custom-fields/values/product/sku", json={"values": {s_key: "Осень"}}).status_code == 422
    assert client.put("/v3/custom-fields/values/product/sku", json={"values": {w_key: "abc"}}).status_code == 422
    assert client.put("/v3/custom-fields/values/product/sku", json={"values": {l_key: "javascript:alert(1)"}}).status_code == 422
    assert client.put("/v3/custom-fields/values/product/sku", json={"values": {w_key: "300"}, "versions": {w_key: 7}}).status_code == 409
    assert client.put("/v3/custom-fields/values/product/secret", json={"values": {w_key: "1"}}).status_code == 404  # other tenant
    cleared = client.put("/v3/custom-fields/values/product/sku", json={"values": {w_key: None}, "versions": {w_key: 1}}).json()
    assert cleared[w_key]["value"] is None and cleared[w_key]["version"] == 2
    listed = client.get("/v3/custom-fields/values", params={"entity": "product", "ids": "sku,empty,secret"}).json()["items"]
    assert set(listed) == {"sku", "empty"} and listed["sku"][s_key]["value"] == "Зима"
    # An option in use cannot be removed; hiding the field hides its values.
    assert client.patch("/v3/custom-fields/" + season.json()["id"], json={"version": 1, "options": ["Лето"]}).status_code == 422
    assert client.patch("/v3/custom-fields/" + season.json()["id"], json={"version": 1, "active": False}).status_code == 200
    assert s_key not in client.get("/v3/custom-fields/values", params={"entity": "product", "ids": "sku"}).json()["items"]["sku"]
    with Session(engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == "custom_field.values_saved"))


def test_expense_and_task_fields_follow_object_visibility(client, populated):
    as_role("head")
    field = client.post("/v3/custom-fields", json={"entity": "task", "label": "Проект", "type": "text"}).json()
    assert client.put("/v3/custom-fields/values/task/task", json={"values": {field["key"]: "Запуск"}}).status_code == 200
    assert client.put("/v3/custom-fields/values/task/other-task", json={"values": {field["key"]: "x"}}).status_code == 404
    as_role("designer")
    assert client.get("/v3/custom-fields", params={"entity": "expense"}).status_code == 403


def test_product_fields_appear_in_ai_table_source(client, populated):
    as_role("head")
    field = client.post("/v3/custom-fields", json={"entity": "product", "label": "Вес нетто, г", "type": "number"}).json()
    client.put("/v3/custom-fields/values/product/sku", json={"values": {field["key"]: "250"}})
    columns = client.get("/v3/tables/system:products/columns").json()
    keys = [c["key"] for c in columns["items"]] if "items" in columns else [c["key"] for c in columns["columns"]]
    assert "cf_" + field["key"] in keys
    rows = client.get("/v3/tables/system:products/rows").json()["items"]
    row = next(r for r in rows if r["id"] == "sku")
    assert row["cells"]["cf_" + field["key"]] == "250"
