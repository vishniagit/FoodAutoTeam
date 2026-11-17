"""Release 10: company task types with stages; «если → то» automations run by the worker."""
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.automation_models import Automation, AutomationRun
from apps.api.main import app
from apps.api.models import Notification, Task
from apps.api.security import actor
from apps.api.services import automations
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


def as_role(role, identity="person"):
    app.dependency_overrides[actor] = lambda: user(role, identity=identity)


def test_company_task_type_defaults_and_stages(client, populated):
    as_role("marketplace_manager")
    assert client.post("/v3/task-types/company", json={"name": "Запуск акции", "role": "marketplace_manager"}).status_code == 403
    as_role("head")
    created = client.post("/v3/task-types/company", json={"name": "Запуск акции", "role": "marketplace_manager", "due_days": 3,
        "checklist": ["Выбрать товары", "Согласовать цены"], "stages": ["Подготовка", "Запущена", "Итоги"]})
    assert created.status_code == 201, created.text
    kind = created.json()
    assert kind["code"].startswith("c_")
    task = client.post("/v3/tasks", json={"title": "Акция ноябрь", "role": "marketplace_manager", "type_code": kind["code"]})
    assert task.status_code == 201, task.text
    body = task.json()
    assert body["type_code"] == kind["code"] and body["stage"] == "Подготовка"
    assert [c["label"] for c in body["checklist"]] == ["Выбрать товары", "Согласовать цены"] and body["due_at"]
    moved = client.put(f"/v3/tasks/{body['id']}/stage", json={"version": body["version"], "stage": "Запущена"})
    assert moved.status_code == 200, moved.text and moved.json()["stage"] == "Запущена"
    assert client.put(f"/v3/tasks/{body['id']}/stage", json={"version": moved.json()["version"], "stage": "Нет такого"}).status_code == 422
    assert client.post("/v3/tasks", json={"title": "Другая", "role": "marketplace_manager", "type_code": "c_missing"}).status_code == 422


def test_automation_creates_task_and_notifies_once_without_loops(client, populated, engine):
    as_role("head")
    rule = client.post("/v3/automations", json={"name": "Срочное → руководителю", "trigger": "task.created",
        "conditions": [{"field": "priority", "op": "eq", "value": "high"}],
        "actions": [{"type": "create_task", "title": "Проверить срочную: {title}", "role": "head", "priority": "high"},
                    {"type": "notify", "roles": ["head"], "text": "Новая срочная задача: {title}"}]})
    assert rule.status_code == 201, rule.text
    assert client.post("/v3/automations", json={"name": "x", "trigger": "nope", "actions": [{"type": "notify", "roles": ["head"], "text": "t"}]}).status_code == 422
    # Before the rule nothing is processed; after it, a high-priority task fires once.
    client.post("/v3/tasks", json={"title": "Обычная задача", "role": "head"})
    client.post("/v3/tasks", json={"title": "Горит поставка", "role": "head", "priority": "high"})
    first = automations.tick(engine)
    assert first["done"] == 1, first
    second = automations.tick(engine)
    assert second["done"] == 0  # the automation's own task does not trigger it again
    with Session(engine) as db:
        created = db.scalars(select(Task).where(Task.source == "condition.automation")).all()
        assert [t.title for t in created] == ["Проверить срочную: Горит поставка"]
        assert db.scalar(select(Notification).where(Notification.kind == "automation")).title == "Новая срочная задача: Горит поставка"
        assert db.scalar(select(Automation)).run_count == 1
        assert len(db.scalars(select(AutomationRun)).all()) == 1
    runs = client.get(f"/v3/automations/{rule.json()['id']}/runs").json()["items"]
    assert runs[0]["status"] == "done"


def test_trial_counts_matching_events_and_product_trigger(client, populated, engine):
    as_role("head")
    client.post("/v3/tasks", json={"title": "Горит", "role": "head", "priority": "high"})
    trial = client.post("/v3/automations/trial", json={"name": "t", "trigger": "task.created",
        "conditions": [{"field": "priority", "op": "eq", "value": "high"}], "actions": [{"type": "notify", "roles": ["head"], "text": "x"}]})
    assert trial.status_code == 200, trial.text
    assert trial.json()["matched"] >= 1 and trial.json()["checked"] >= trial.json()["matched"]
    rule = client.post("/v3/automations", json={"name": "Пауза → логисту", "trigger": "product.paused",
        "conditions": [{"field": "reason", "op": "eq", "value": "season"}],
        "actions": [{"type": "create_task", "title": "Вывезти остаток: {name}", "role": "logistician"}]})
    assert rule.status_code == 201, rule.text
    assert client.post("/v3/products/catalog/status", json={"ids": ["sku"], "status": "paused", "reason": "season"}).status_code == 200
    assert automations.tick(engine)["done"] == 1
    with Session(engine) as db:
        task = db.scalar(select(Task).where(Task.source == "condition.automation"))
        assert task.title.startswith("Вывезти остаток") and task.object_ref == "sku" and task.role == "logistician"
