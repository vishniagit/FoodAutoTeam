"""P15 read-only stand inventory and acceptance on a bounded local copy."""
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from shutil import rmtree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.platform_autopilot_browser_fixture import stand_environment


def main():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, select, func, text
    from sqlalchemy.orm import Session
    from apps.api.main import app
    from apps.api.models import Base, SKU, Task, Audit
    from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceAccount as Account
    from apps.api.services import platform_catalog
    from apps.api.domains.platform_v3.catalog_schemas import BatchMapping, MapItem
    from apps.api.security import PERMISSIONS
    config = stand_environment()
    stand = create_engine(config['DATABASE_URL'])
    assert stand.url.database == 'slimteam_stand'
    temporary = Path(tempfile.mkdtemp(prefix='codex-P15-replay-'))
    local = create_engine('sqlite:///'+str(temporary/'replay.db'))
    Base.metadata.create_all(local)
    result = {'database': 'slimteam_stand', 'read_only': True, 'roles': {}, 'counts': {}}
    try:
        with stand.connect() as connection:
            connection.execute(text('SET TRANSACTION READ ONLY'))
            with Session(bind=connection) as source, Session(local) as destination:
                from apps.api.local_account_models import LocalAccount
                tenant = source.scalar(select(LocalAccount.tenant_id).where(LocalAccount.login == 'stand-head'))
                assert tenant
                for action in ('assortment.offer_linked', 'assortment.sku_created'):
                    result['counts'][action] = source.scalar(select(func.count()).select_from(Audit).where(Audit.tenant_id == tenant, Audit.action == action))
                result['counts']['marketplace_mapping_tasks'] = source.scalar(select(func.count()).select_from(Task).where(Task.tenant_id == tenant, Task.source == 'marketplace_mapping'))
                result['counts']['linked_offers'] = source.scalar(select(func.count()).select_from(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None)))
                for model in (SKU, Account, Offer, Task):
                    query = select(model).where(model.tenant_id == tenant)
                    if model is Task: query = query.where(Task.source == 'marketplace_mapping')
                    for row in source.scalars(query.limit(10001)):
                        values = {c.name: getattr(row, c.name) for c in model.__table__.columns}
                        destination.add(model(**values))
                destination.commit()
                for role in ('head', 'marketplace_manager', 'designer'):
                    user = {'id': 'p15-read-only', 'tenant_id': tenant, 'roles': [role], 'demo': False}
                    started = perf_counter()
                    choices = platform_catalog.choices(source, user)
                    result['roles'][role] = {'choices': len(choices['items']), 'choice_ms': round((perf_counter()-started)*1000, 2),
                        'catalog_write': 'catalog.write' in PERMISSIONS[role], 'compliance_read': 'compliance.read' in PERMISSIONS[role]}
                    started = perf_counter(); platform_catalog.offers(source, user)
                    result['roles'][role]['offers_ms'] = round((perf_counter()-started)*1000, 2)
                    if choices['items']:
                        started = perf_counter(); platform_catalog.data(source, user, choices['items'][0]['id'])
                        result['roles'][role]['data_ms'] = round((perf_counter()-started)*1000, 2)
                from apps.api.food_models import FoodSpecification
                from apps.api.sku_attribute_models import SKUAttribute
                from apps.api.core_field_provenance_models import CoreFieldProvenance
                from apps.api.workspace_models import QualityDocument, ImportBatch
                for model in (FoodSpecification, SKUAttribute, CoreFieldProvenance, QualityDocument):
                    result['counts'][model.__tablename__] = source.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant))
                result['counts']['matrix_imports'] = source.scalar(select(func.count()).select_from(ImportBatch).where(ImportBatch.tenant_id == tenant, ImportBatch.stream == 'catalog:xlsx-staging'))
            alembic = Config(str(ROOT/'alembic.ini')); alembic.attributes['connection'] = connection
            try:
                command.check(alembic)
                result['alembic'] = 'No new upgrade operations detected'
            except Exception as error:
                result['alembic'] = type(error).__name__+': '+str(error)
        # Replay all historical mapping tasks and mappings on the disposable copy.
        actor = {'id': 'p15-local-replay', 'tenant_id': tenant, 'roles': ['head'], 'demo': False}
        with Session(local) as db:
            offers = list(db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None)).order_by(Offer.id)))
            skus = {r.id: r for r in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
            before = db.scalar(select(func.count()).select_from(Task).where(Task.source == 'marketplace_mapping', Task.status.not_in(['done', 'cancelled'])))
            accepted = [o for o in offers if o.sku_id in skus and skus[o.sku_id].status != 'archived' and o.unit_factor and o.packaging in {'single', 'product', 'pack', 'multipack', 'bundle'}]
            for start in range(0, len(accepted), 100):
                platform_catalog.map_batch(db, actor, BatchMapping(items=[MapItem(offer_id=o.id, version=o.version, sku_id=o.sku_id,
                    sku_version=skus[o.sku_id].version, packaging='product' if o.packaging == 'single' else o.packaging, unit_factor=o.unit_factor) for o in accepted[start:start+100]]))
            result['replay'] = {'local_only': True, 'mapped': len(accepted), 'archived_not_editable': sum(skus[o.sku_id].status == 'archived' for o in offers),
                'unknown_units_need_manual_confirmation': sum(not o.unit_factor for o in offers),
                'unknown_units_offer_ids': [o.id for o in offers if not o.unit_factor],
                'open_tasks_before': before, 'open_tasks_after': db.scalar(select(func.count()).select_from(Task).where(Task.source == 'marketplace_mapping', Task.status.not_in(['done', 'cancelled'])))}
        output = ROOT/'docs/platform/reports/P15-evidence/stand.json'
        output.parent.mkdir(parents=True, exist_ok=True); output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        local.dispose(); stand.dispose(); rmtree(temporary)


if __name__ == '__main__': main()
