"""The offline demo-seed removal deletes the synthetic records only."""
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU
from apps.api.demo_workspace import seed_workspace
from apps.api.demo_design import seed_creative_workspace
from scripts.remove_demo_seed import remove
from test_api import client


def test_removes_every_seed_record_and_keeps_real_products(client):
    with Session(app.state.engine) as db:
        seed_workspace(db); seed_creative_workspace(db)
        # A real product that reuses a seed code under its own name stays.
        db.add(SKU(tenant_id='demo', code='ST-007', name='Настоящий товар', category='Снеки', stock=1, price=Decimal(1), cost=Decimal(1), channels=[], status='active'))
        db.query(SKU).filter(SKU.tenant_id=='demo', SKU.code=='ST-006').update({'name': 'Переименованный настоящий набор'})
        db.commit()
        counts = remove(db, 'demo'); db.commit()
        assert counts['skus'] == 5 and counts['finance_lines'] > 0 and counts['suppliers'] == 1 and counts['crm_deals'] == 1
        left = set(db.scalars(select(SKU.code).where(SKU.tenant_id == 'demo')))
        assert left == {'ST-006', 'ST-007'}
        assert all(v == 0 for v in remove(db, 'demo').values())


def test_reseeded_examples_on_real_products_are_removed_without_touching_marketplace_data(client):
    from datetime import date
    from sqlalchemy import delete, func
    from apps.api.models import Audit
    from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer, MarketplaceFact
    from apps.api.workspace_models import ProductPolicy, FinanceLine, Review, ContentCard
    with Session(app.state.engine) as db:
        db.execute(delete(SKU).where(SKU.tenant_id == 'demo'))
        real = SKU(tenant_id='demo', code='real-001', name='Настоящий товар', category='Еда', stock=25, price=100, cost=20, channels=['WB'], status='active')
        db.add(real); db.flush(); real_id = real.id
        account = MarketplaceAccount(tenant_id='demo', provider='wb', account_key='real', label='WB', secret_ref='env:synthetic')
        db.add(account); db.flush()
        db.add(MarketplaceOffer(tenant_id='demo', account_id=account.id, external_sku='actual-offer', article=real.code, name=real.name, sku_id=real.id))
        db.add(MarketplaceFact(tenant_id='demo', account_id=account.id, kind='sales', source_id='actual-sale', external_sku='actual-offer', day=date(2026,10,1), category='sale', amount=220, quantity=2, raw={}, payload_hash='0'*64, job_id='actual-job'))
        db.commit()
        seed_workspace(db); seed_creative_workspace(db)
        counts = remove(db, 'demo'); db.commit()
        assert counts['finance_lines'] == 3 and counts['product_policies'] == 1
        assert counts['content_cards'] == 1 and counts['reviews'] == 1 and counts['skus'] == 0
        db.expire_all()
        assert db.get(SKU, real_id).name == 'Настоящий товар' and db.get(SKU, real_id).stock == 25
        assert db.scalar(select(func.count(MarketplaceAccount.id))) == 1
        assert db.scalar(select(func.count(MarketplaceOffer.id))) == 1
        assert db.scalar(select(func.sum(MarketplaceFact.amount))) == Decimal(220)
        assert db.scalar(select(func.count(ProductPolicy.id))) == 0
        assert db.scalar(select(func.count(Review.id))) == 0
        assert db.scalar(select(func.count(ContentCard.id))) == 0
        assert db.scalar(select(func.count(FinanceLine.id))) == 0
        assert db.scalar(select(Audit.id).where(Audit.action == 'demo.seed_removed'))


def test_cleanup_marker_stops_every_seed_entrypoint_even_for_empty_catalog(client):
    from sqlalchemy import func
    from apps.api.main import seed
    from apps.api.demo_workspace import demo_seed_disabled
    from apps.api.workspace_models import Supplier, BrandPreset, Customer, FinanceLine, ImportBatch
    with Session(app.state.engine) as db:
        seed_workspace(db); seed_creative_workspace(db)
        remove(db, 'demo'); db.commit()
        assert demo_seed_disabled(db)
        seed(db); seed_workspace(db); seed_creative_workspace(db); db.commit()
        for model in (SKU, Supplier, BrandPreset, Customer, FinanceLine, ImportBatch):
            assert db.scalar(select(func.count(model.id)).where(model.tenant_id == 'demo')) == 0


def test_preview_is_read_only_and_has_no_cleanup_marker(client):
    from sqlalchemy import text, func
    from apps.api.models import Audit
    from scripts.remove_demo_seed import plan, assert_no_working_references
    with Session(app.state.engine) as db:
        seed_workspace(db); seed_creative_workspace(db)
        db.execute(text('PRAGMA query_only=ON'))
        try:
            selected = plan(db, 'demo')
            assert_no_working_references(db, selected)
            assert len(selected['skus']) == 6 and len(selected['finance_lines']) == 18
            assert db.scalar(select(func.count(Audit.id)).where(Audit.action == 'demo.seed_removed')) == 0
        finally:
            db.execute(text('PRAGMA query_only=OFF'))


def test_real_dependants_block_cleanup_before_any_delete(client):
    import pytest
    from sqlalchemy import func
    from apps.api.workspace_models import PurchaseOrder, Supplier, FinanceLine
    with Session(app.state.engine) as db:
        seed_workspace(db); seed_creative_workspace(db)
        order = db.scalar(select(PurchaseOrder))
        order.note = 'Рабочий заказ поставщику'; order.version += 1
        db.commit()
        before = db.scalar(select(func.count(FinanceLine.id)))
        with pytest.raises(ValueError, match='Working references prevent cleanup'):
            remove(db, 'demo')
        assert db.scalar(select(func.count(FinanceLine.id))) == before
        assert db.scalar(select(func.count(Supplier.id))) == 1
        assert db.get(PurchaseOrder, order.id).note == 'Рабочий заказ поставщику'


def test_changed_preview_is_rejected_and_foreign_tenant_is_preserved(client):
    import pytest
    from apps.api.workspace_models import ContentCard
    from scripts.remove_demo_seed import plan, fingerprint
    with Session(app.state.engine) as db:
        seed_workspace(db); seed_creative_workspace(db)
        foreign = SKU(tenant_id='other', code='ST-001', name='Гранола с миндалём', category='Еда', stock=2, price=10, cost=1, channels=[], status='active')
        db.add(foreign); db.commit(); foreign_id = foreign.id
        expected = fingerprint(plan(db, 'demo'))
        card = db.scalar(select(ContentCard).where(ContentCard.tenant_id == 'demo'))
        card.version += 1; card.description = 'Настоящие данные карточки'; db.commit()
        with pytest.raises(ValueError, match='preview has changed'):
            remove(db, 'demo', expected)
        assert db.get(SKU, foreign_id).stock == 2
        assert db.scalar(select(SKU.id).where(SKU.tenant_id == 'demo'))


def test_original_seed_tasks_are_removed_but_a_later_real_task_with_same_title_is_kept(client):
    from datetime import timedelta
    from sqlalchemy import func
    from apps.api.models import Task, now
    with Session(app.state.engine) as db:
        real = Task(tenant_id='demo', title='Сверить выплату Ozon за неделю', role='finance', priority='high', status='open',
                    created_at=now()+timedelta(days=1), due_at=now()+timedelta(days=2), source='manual')
        db.add(real); db.commit(); real_id = real.id
        counts = remove(db, 'demo'); db.commit()
        assert counts['tasks'] == 6
        assert db.scalar(select(func.count(Task.id)).where(Task.tenant_id == 'demo')) == 1
        assert db.get(Task, real_id).status == 'open'
