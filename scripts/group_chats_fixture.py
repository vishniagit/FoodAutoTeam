"""Personal test accounts in an owned database; no real conversations or delivery."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.main import seed
from apps.api.local_account_models import LocalAccount
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import Employee


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    destination = parser.parse_args().database.resolve()
    if destination.exists() or not destination.is_relative_to(ROOT / 'artifacts/group-chats/runtime'):
        raise SystemExit('Use a new database below artifacts/group-chats/runtime only')
    engine = create_engine('sqlite:///' + str(destination))
    migrate(engine)
    with Session(engine) as db:
        seed(db)
        password = hash_password('Synthetic-group-chats-preview-2026')
        for project in ('desktop', 'mobile-320', 'mobile-390'):
            for role, name in [('head', 'Руководитель'), ('buyer', 'Анна Закупки'),
                               ('designer', 'Мария Дизайн'), ('analyst', 'Другой сотрудник')]:
                identity = 'chat-' + project + '-' + role
                tenant = 'chat-preview-' + project
                db.add(LocalAccount(id=identity, tenant_id=tenant, login=identity, roles=[role],
                                    password_hash=password, active=True))
                db.add(Employee(tenant_id=tenant, name=name, roles=[role],
                                subject='local:' + identity, active=True))
        db.commit()
    engine.dispose()
    print('Synthetic chat accounts created; no external delivery or worker')


if __name__ == '__main__':
    main()
