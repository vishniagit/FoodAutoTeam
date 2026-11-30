"""Lots by shelf life: soon, quarantine, write-off with approval."""
from datetime import timedelta
from uuid import uuid4
from test_api import client,login
# Business days are Moscow days, as in the service.
from apps.api.services.recurring_v2 import today


def test_tasks_about_lots_documents_and_contracts_open_their_screens(client):
    from sqlalchemy.orm import Session
    from apps.api.main import app
    from apps.api.services.operations import exception_task
    login(client)
    with Session(app.state.engine) as db:
        ids=[exception_task(db,'demo',kind,ref,'Проверка ссылки '+kind,'head').id for kind,ref in [('lot_expiring','L1'),('inventory_disposal_approve','D1'),('quality_doc_expiring','Q1'),('contract_review','C1')]]
        db.commit()
    hrefs=[client.get(f'/v3/tasks/{i}').json()['href'] for i in ids]
    assert hrefs==['/supply/lots?lot=L1','/supply/lots?disposal=D1','/products/documents?doc=Q1','/supply/contracts?contract=C1']
