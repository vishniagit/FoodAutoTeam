"""Recent Ozon windows must not close older, still unanswered questions."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client
from test_marketplace_work import setup, capture, finish, DAY
from test_ozon_questions import question
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact as Fact


def test_recent_ozon_question_capture_preserves_older_waiting_question(client, monkeypatch):
    account = setup(client, monkeypatch)['ozon']
    older = {**question('older'), 'published_at': str(DAY-timedelta(days=45))+'T10:00:00Z'}
    finish(capture(client, account, 'questions', since=DAY-timedelta(days=60), until=DAY-timedelta(days=30)), [older])
    finish(capture(client, account, 'questions', since=DAY-timedelta(days=29)), [question('recent', status='PROCESSED')])
    with Session(app.state.engine) as db:
        rows = {row.source_id: row for row in db.scalars(select(Fact).where(Fact.tenant_id == 'demo', Fact.account_id == account['id'], Fact.kind == 'questions'))}
        assert rows['older'].category == 'waiting'
        assert rows['older'].revision == 1
        assert rows['recent'].category == 'closed'
    data = client.get('/v2/sales/reviews/questions').json()
    assert any(row['id'] == account['id']+':older' for row in data['waiting'])
