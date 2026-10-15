"""Sales report rows point to our product when the marketplace offer is linked to one."""
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client
from test_workspace_v2 import sources
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceOffer as Offer
from apps.api.domains.marketplace_reports import linked


def test_report_rows_get_product_ids(client):
    a,b,o1,o2=sources()
    with Session(app.state.engine) as db:
        sku=db.scalars(select(SKU).where(SKU.tenant_id=="demo")).first()
        db.get(Offer,o1).sku_id=sku.id;db.commit()
        result={"sources":[{"provider":"wb","report":{"products":[{"sku":"123"},{"sku":"999"}]}},{"provider":"ozon","report":None}]}
        rows=linked(db,"demo",result)["sources"][0]["report"]["products"]
        assert rows[0]["product_id"]==sku.id and rows[1]["product_id"] is None
        assert linked(db,"other",{"sources":[{"provider":"wb","report":{"products":[{"sku":"123"}]}}]})["sources"][0]["report"]["products"][0]["product_id"] is None
