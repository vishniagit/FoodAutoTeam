"""Time on tasks: entries on a task with names and total, own-only for staff, and the team report."""
from datetime import date
from uuid import uuid4
from test_api import client,login


def test_task_time_entries_scope_and_report(client):
    login(client)
    t=client.post("/tasks",json={"title":"Проверить маркировку "+uuid4().hex[:6],"role":"buyer","priority":"normal","due_days":2});assert t.status_code==201,t.text
    task=t.json()
    empty=client.get(f"/v2/tasks/{task['id']}/time").json()
    assert empty["items"]==[] and empty["total"]==0 and empty["can_add"] and empty["scope"]=="all" and empty["from"]==empty["today"]
    def add(m,note,final=False):
        r=client.post("/effort/measurements",json={"task_id":task["id"],"task_version":task["version"],"operation_key":"op-"+uuid4().hex,"idempotency_key":uuid4().hex,
            "worked_on":date.today().isoformat(),"minutes":m,"source_note":note,"final_for_task":final});return r
    assert add("45","Сверил этикетки").status_code==201
    assert add("30.4","Созвон с поставщиком").status_code==201
    assert add("10","Итог",final=True).status_code==422
    d=client.get(f"/v2/tasks/{task['id']}/time").json()
    assert d["total"]==75 and len(d["items"])==2 and all(i["mine"] and i["can_void"] for i in d["items"]) and not d["final"]
    v=client.post(f"/effort/measurements/{d['items'][0]['id']}/void",json={"version":d["items"][0]["version"],"reason":"Ошибся задачей"});assert v.status_code==200,v.text
    assert client.get(f"/v2/tasks/{task['id']}/time").json()["total"]==75-d["items"][0]["minutes"]
    rep=client.get("/v2/tasks/time?days=7").json()
    assert rep["scope"]=="all" and len(rep["daily"])==7 and rep["total"]>=rep["daily"][-1]["minutes"]>0
    assert any(x["id"]==task["id"] and x["open"] for x in rep["top"]) and any(k["kind"]=="Задачи без шаблона" for k in rep["kinds"])
    assert client.get("/v2/tasks/time?days=3").status_code==422
    login(client,"buyer")
    own=client.get(f"/v2/tasks/{task['id']}/time").json();assert own["scope"]=="own" and own["items"]==[]
    assert client.get("/v2/tasks/time").json()["scope"]=="own"
    assert client.get("/v2/tasks/nope/time").status_code==404
