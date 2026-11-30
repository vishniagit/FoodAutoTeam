import hashlib
from datetime import timedelta
import pytest
from sqlalchemy import select, create_engine, text
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import OIDCSession, Task, now
from apps.api.security import actor, ROLES
from test_api import client, login


def task(client, **changes):
    response = client.post('/v3/tasks', json={'title': 'Проверить образцы партии', 'role': 'buyer', **changes})
    assert response.status_code == 201, response.text
    return response.json()


def assigned_count(identity, role=None):
    with Session(app.state.engine) as db:
        rows = list(db.scalars(select(Task).where(Task.assignee_id == identity, Task.status.not_in(('done', 'cancelled')))))
        return sum(role is None or row.role == role for row in rows)


def test_employee_migration_keeps_old_tasks_and_refuses_lossy_downgrade(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config = Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, '897768f6e85b')
        connection.execute(text("INSERT INTO tasks (id,tenant_id,title,role,status,priority,source,due_at,version,created_at,updated_at) VALUES ('old','demo','Old task','buyer','open','normal','manual','2030-01-01',1,'2026-01-01','2026-01-01')"))
        command.upgrade(config, 'head')
        assert connection.execute(text("SELECT assignee_id FROM tasks WHERE id='old'")).scalar() is None
        connection.execute(text("INSERT INTO employees (id,tenant_id,name,subject,roles,active,version,created_at,updated_at) VALUES ('employee','demo','Demo',NULL,'[\"buyer\"]',1,1,'2026-01-01','2026-01-01')"))
        with pytest.raises(RuntimeError, match='Cannot downgrade employee directory'):
            command.downgrade(config, '897768f6e85b')
        assert connection.execute(text('SELECT COUNT(*) FROM employees')).scalar() == 1
        assert connection.execute(text("SELECT title FROM tasks WHERE id='old'")).scalar() == 'Old task'
    engine.dispose()
