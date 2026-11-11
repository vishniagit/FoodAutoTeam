"""Create owned synthetic data for visual acceptance; never reads the working database."""
from hashlib import sha256
from pathlib import Path
import sys
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps.api.database import migrate
from apps.api.main import seed
from apps.api.demo_workspace import seed_workspace
from apps.api.demo_design import seed_creative_workspace
from apps.api.domains.approvals import ensure_workspace
from apps.api.local_account_models import LocalAccount
from apps.api.models import SKU
from apps.api.opex_models import CashPayrollGrant
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import Employee


def main():
    destination = Path(sys.argv[1]).resolve()
    owned = [ROOT / 'artifacts' / audit / 'runtime' for audit in ('visual-audit-20261109', 'business-process-review-20261111')]
    if destination.exists() or not any(destination.is_relative_to(directory) for directory in owned):
        raise SystemExit('An owned new visual fixture is required')
    engine = create_engine('sqlite:///' + str(destination))
    migrate(engine)
    with Session(engine) as db:
        seed(db)
        ensure_workspace(db, 'demo')
        seed_workspace(db)
        seed_creative_workspace(db)
        password = hash_password('Synthetic-visual-standard-2026')
        for identity, role in [('visual-admin', 'admin'), ('visual-reader', 'analyst')]:
            db.add(LocalAccount(id=identity, tenant_id='demo', login=identity,
                                roles=[role], password_hash=password, active=True))
            db.add(Employee(tenant_id='demo', subject='local:' + identity, active=True,
                            name='Учебный сотрудник ' + role, roles=[role]))
        db.add(CashPayrollGrant(tenant_id='demo', subject_hash=sha256(b'local:visual-admin').hexdigest(),
                               source_ref='Synthetic visual fixture'))
        sku = db.scalar(select(SKU).where(SKU.tenant_id == 'demo').order_by(SKU.code))
        if sku:
            sku.name = 'Гранола с миндалём без добавленного сахара — набор из двух упаковок по 300 граммов'
        db.commit()
    engine.dispose()
    print('Owned synthetic visual fixture ready')


if __name__ == '__main__':
    main()
