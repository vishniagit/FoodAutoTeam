"""Native SQL scope clauses in owned independent preparation schema."""
from sqlalchemy.orm import Session,aliased
from sqlalchemy import select,func
from apps.api.models import SKU
from apps.api.services import access_scope_guard as guard
from tests.test_access_policy_postgres import native
from tests.test_access_scope_guard import seed_skus,limited

def test_native_exact_count_limit_alias_and_unicode_unknown(native):
    seed_skus(native)
    with Session(native) as db:
        c=limited();query=guard.visible_sku_ids(db,c)
        assert db.scalar(select(func.count()).select_from(query.subquery()))==1
        assert db.scalars(query.order_by(SKU.id).limit(1)).all()==['2-visible']
        alias=aliased(SKU);assert db.scalars(guard.visible_sku_ids(db,c,alias)).all()==['2-visible']
        unknown=limited(brands={'mode':'allowlist','values':['Alpha'],'allow_unknown':True},categories={'mode':'allowlist','values':['Food'],'allow_unknown':True})
        assert set(db.scalars(guard.visible_sku_ids(db,unknown)))=={'2-visible','5-null','6-unicode'}
        assert not db.scalars(guard.visible_sku_ids(db,limited(brands={'mode':'allowlist','values':[]}))).all()
