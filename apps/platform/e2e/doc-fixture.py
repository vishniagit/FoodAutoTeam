"""Disposable teaching company, served by the actual platform API."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
import os
import json
from pathlib import Path
from random import Random
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo
import sys
from threading import Event, Thread

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
work = Path(os.environ["TMPDIR"]).resolve()
shop_profile = os.getenv("DOC_PROFILE") == "shop"
ux4_profile = os.getenv("DOC_PROFILE") == "ux4"
bank1_profile = os.getenv("DOC_WORK_PREFIX") == "codex-BANK1-browser"
err_profile = os.getenv("DOC_PROFILE") == "err"
aig_profile = os.getenv("DOC_PROFILE") == "aig"
api_port, preview_port = {
    "docs": (13297, 13296),
    "err": (13297, 13296),
    "shop": (13299, 13298),
    "ux4": (13303, 13302),
    "aig": (13311, 13310),
    "ext1": (13313, 13312),
}[os.getenv("DOC_PROFILE", "docs")]
work_prefix = os.environ["DOC_WORK_PREFIX"] + "-"
if work.parent != Path("/tmp") or not work.name.startswith(work_prefix):
    raise SystemExit("Запустите стенд через e2e/doc-run.sh")
if not (work / "socket/.s.PGSQL.5432").is_socket():
    raise SystemExit("Для стенда нужен собственный Unix-сокет PostgreSQL")
if (work / "seeded").exists():
    raise SystemExit("Для стенда нужен пустой временный каталог")
os.environ.update(
    DATABASE_URL=f"postgresql+psycopg://doc@/postgres?host={work / 'socket'}",
    AUTO_MIGRATE="false",
    MARKETPLACE_TENANT_ID="ms8",
    WB_API_TOKEN="fixture.eyJhY2MiOjF9.fixture",
    WB_ACCOUNT_ID="one",
    OZON_ACCOUNT_ID="one",
    OZON_CLIENT_ID="fixture",
    OZON_API_KEY="fixture",
    OZON_PERFORMANCE_CLIENT_ID="fixture" if shop_profile else "",
    OZON_PERFORMANCE_CLIENT_SECRET="fixture" if shop_profile else "",
    YANDEX_API_TOKEN="fixture",
    YANDEX_BUSINESS_ID="1",
    WEB_ORIGIN=f"http://127.0.0.1:{preview_port}",
    PLATFORM_MODE="true",
    LOCAL_AUTH_ENABLED="true",
    COOKIE_SECURE="false",
    DEMO_MODE="false",
    AI_PROVIDER="none",
    TELEGRAM_REPORT_MENU_ENABLED="false",
    AUTOPILOT_LIVE_WRITES="false",
    AUTOPILOT_LIVE_KINDS="",
    PLATFORM_PRODUCT_SNAPSHOT_WORKER_ENABLED="false",
    REQUEST_LIMITS_ENABLED="false",
    TZ="Europe/Moscow",
)


def block_network(event, _args):
    if event in {
        "socket.connect", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo",
        "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo",
    }:
        raise PermissionError("Исходящие соединения на учебном стенде запрещены")


sys.addaudithook(block_network)

import uvicorn
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from apps.api.ai_table_models import AICellRun, AITable, AITableCellHistory, AITableColumn, AITableRow, AITableView
from apps.api.autopilot_models import AutopilotPolicy
from apps.api.calculation_models import ProductCostVersion
from apps.api.catalog_matrix_models import SKUCodeAlias
from apps.api.chat_models import ChatMember, ChatMessage, GroupChat
from apps.api.database import migrate
from apps.api.domains import public_site
from apps.api.finance_source_models import FinancialLinkedSource
from apps.api.food_models import FoodSpecification
from apps.api.knowledge_models import KnowledgeDocument, KnowledgeVersion
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_analytics_models import MarketplaceStockDay
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceJob, MarketplaceOffer, MarketplaceSnapshot, MarketplaceStream
from apps.api.models import SKU, Audit, Notification, Task, TaskApproval, now
from apps.api.opex_models import CashAccount, CashCategory, CashMonthlyPlan, CashPayrollGrant, CashRule, OpexEntry
from apps.api.platform_models import PlatformUserPrefs
from apps.api.pnl_models import PnlBudgetLine, PnlManualLine, PnlMonth, PnlRevision
from apps.api.report_models import BITS, Dashboard, FactSKUDay, SavedReport
from apps.api.services import platform_snapshots, pnl, processes_v2, site_api
from apps.api.services.catalog_matrix_workbook import write_book
from apps.api.services.local_auth import hash_password
from apps.api.services.product_policy_defaults import initialize
from apps.api.services.site_api import SiteError
from apps.api.services.site_credentials import PublicSiteState
from apps.api.site_models import ApiClient, ApiClientUsage, ProductTag, ProductTagAssignment, SiteCategory, SiteHiddenReview, SiteProduct, SiteProductCategory, SiteProfile
from apps.api.system_health_models import SystemHealthCheck
from apps.api.warehouse_stock_models import OnecStockSettings, WarehouseStockRow, WarehouseStockSnapshot
from apps.api.workspace_models import BrandPreset, BundleComponent, ContentCard, DesignAsset, DesignProject, Employee, Idea, ImportBatch, OutboxEvent, PurchaseOrder, QualityDocument, Receipt, SalesDay, Supplier
from apps.api.workspace_v2_models import WorkspaceProcess, WorkspaceProductDetail, WorkspaceReplyTemplate
from tests.ms8_fixture import TENANT, seed as seed_analytics

HEAD = "local:doc-head"
PASSWORD = "doc-local-fixture-only"
BRAND = "Тихий овёс"
PROVIDERS = {"wb": "WB", "ozon": "Ozon", "ym": "Яндекс Маркет"}
CATALOG_EXAMPLES = {
    "issues": ("TO-151", "Арахис печёный с паприкой", 28),
    "clean": ("TO-152", "Арахис с морской солью", 340),
    "no-ads": ("TO-153", "Арахис медовой обжарки", 8),
    "ozon-only": ("TO-154", "Арахис с чёрным перцем", 274),
    "no-cost": ("TO-155", "Арахис в кунжуте", 96),
    "ym-only": ("TO-156", "Арахис с душистыми травами", 121),
}
SINGLE_CHANNEL = {"ozon-only": "ozon", "ym-only": "ym"}
LOW_STOCK = {"issues", "no-ads", "bulk-13", "bulk-16", "bulk-20"}
STAFF = (
    ("head", "head", "Марина Соколова"),
    ("manager", "marketplace_manager", "Денис Крылов"),
    ("designer", "designer", "Алина Ветрова"),
    ("buyer", "buyer", "Илья Рощин"),
    ("finance", "finance", "Вера Белова"),
    ("logistics", "logistician", "Кирилл Морозов"),
    ("admin", "admin", "Олег Савельев"),
)
TASTES = (
    ("Батончики", ("какао и фундук", "смородина", "финик и миндаль", "яблоко и корица", "кокос", "вишня", "черника")),
    ("Гранола", ("миндаль", "малина", "печёное яблоко", "тыквенные семечки", "морская соль", "груша", "лимон")),
    ("Снеки", ("нут с паприкой", "солёный горох", "гречневые хлебцы", "нут с травами", "сушёное яблоко", "хрустящий овёс", "арахис")),
    ("Сладости без сахара", ("ирис с фундуком", "фруктовая пастила", "какао-кокос", "тёмный шоколад", "клюква", "мармелад с грушей", "семечки с какао")),
    ("Пасты", ("кешью", "арахис с какао", "миндаль", "кунжут")),
)
PALETTE = ["#bc7553", "#7d9267", "#af6c82", "#637e9a", "#d9a44e"]
TODAY = now().astimezone(ZoneInfo("Europe/Moscow")).date()
AT = now().replace(minute=0, second=0, microsecond=0)


def row(model, **fields):
    return model(tenant_id=TENANT, **fields)


def product_art(index, label):
    color = PALETTE[index % len(PALETTE)]
    image = Image.new("RGB", (480, 480), "#f5eee0")
    draw = ImageDraw.Draw(image)
    draw.ellipse((62, 52, 418, 404), fill="#e5dac4")
    draw.ellipse((113, 389, 366, 421), fill="#cec0a9")
    draw.rounded_rectangle((142, 66, 337, 406), radius=24, fill=color)
    draw.rounded_rectangle((155, 126, 324, 335), radius=14, fill="#fffbef")
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    heading = ImageFont.truetype(str(font), 19) if font.exists() else ImageFont.load_default(size=19)
    if font.exists():
        draw.text((240, 158), BRAND, anchor="mm", fill="#2e302a", font=heading)
        draw.text((240, 310), label[:16], anchor="mm", fill="#2e302a", font=heading)
    for bead in range(15):
        x = 174 + (bead * 31 + index * 7) % 126
        y = 193 + (bead * 23) % 91
        draw.ellipse((x, y, x + 11, y + 6), fill=color)
    path = work / "products" / f"pack-{index:02}.webp"
    image.save(path, "WEBP", quality=83)
    return path


def seed_catalog(db):
    for identity, (_, _, stock) in CATALOG_EXAMPLES.items():
        db.get(SKU, identity).stock = stock
    profiles = [(category, taste) for category, tastes in TASTES for taste in tastes]
    extra = list(db.scalars(select(SKU).where(SKU.id.like("bulk-%")).order_by(SKU.id)))
    for index, product in enumerate(extra):
        category, taste = profiles[index]
        product.name = f"{category} · {taste}"
        product.category = category
        product.code = f"TO-{index + 101}"
        product.price = 179 + (index * 41) % 530
        product.cost = 76 + (index * 17) % 193
        product.status = "draft" if index in (0, 8) else "archived" if index == 4 else "active"
        product.stock = 0 if index in (4, 8, 13, 25) else 18 + (index * 13) % 450
        if product.id in LOW_STOCK:
            product.stock = 12 + index % 4 * 6
    for identity, code, name, status in [
        ("doc-bundle", "TO-START", "Набор «Знакомство»", "active"),
        ("doc-bundle-mix", "TO-TRAIL", "Набор «В поход»", "active"),
        ("doc-paused", "TO-SUMMER", "Гранола · летняя ягода", "paused"),
    ]:
        db.add(row(SKU, id=identity, code=code, name=name, category="Гранола" if status == "paused" else "Наборы",
                   price=890, cost=370, stock=28, status=status, status_reason="season" if status == "paused" else None))
        if status != "paused":
            db.add(row(WorkspaceProductDetail, sku_id=identity, is_bundle=True))
            for component, quantity in (("clean", 2), ("bulk-1", 1), ("bulk-3", 3)):
                db.add(row(BundleComponent, bundle_id=identity, component_id=component, quantity=quantity))
    db.flush()
    for identity in ("doc-bundle", "doc-bundle-mix"):
        initialize(db, db.get(SKU, identity))
    db.add(row(MarketplaceOffer, id="doc-unlinked", account_id="wb", external_sku="901",
               article="TO-NUT-NEW", name="Арахис печёный · новая карточка", packaging="product"))

    products = list(db.scalars(select(SKU).order_by(SKU.id)))
    offers = {offer.sku_id: offer for offer in db.scalars(select(MarketplaceOffer)) if offer.sku_id}
    photos = {}
    categories = sorted({product.category for product in products})
    details = {entry.sku_id: entry for entry in db.scalars(select(WorkspaceProductDetail))}
    for index, category in enumerate(categories):
        db.add(row(SiteCategory, id=f"doc-category-{index}", slug=f"category-{index}", name=category, sort=index, hidden=False))
    db.add(row(ProductTag, id="doc-tag-season", name="Сезонное", slug="season", color="success", on_site=True, hidden=False, sort=1))
    db.add(row(ProductTag, id="doc-tag-sample", name="Новая партия", slug="new-lot", color="info", on_site=False, hidden=False, sort=2))
    for index, product in enumerate(products):
        product.brand = BRAND
        photo = product_art(index, product.category)
        photos[product.id] = "/api/doc-products/" + photo.name
        detail = details.get(product.id)
        if detail is None:
            db.add(row(WorkspaceProductDetail, sku_id=product.id, photo_url=photos[product.id]))
        else:
            detail.photo_url = photos[product.id]
        existing = offers.get(product.id)
        channels = (
            (SINGLE_CHANNEL[product.id],) if product.id in SINGLE_CHANNEL else
            tuple(PROVIDERS) if product.status == "active" else ("wb",)
        )
        product.channels = [PROVIDERS[provider] for provider in channels]
        if existing:
            existing.name = product.name
            existing.article = product.code
        for p in channels:
            if existing and existing.account_id == p:
                continue
            external = str(1000 + index)
            db.add(row(MarketplaceOffer, id=f"doc-{product.id}-{p}", account_id=p, sku_id=product.id,
                       external_sku=external, product_id=external, article=product.code,
                       name=product.name, unit_factor=1, packaging="product", confirmed_by=HEAD))
        if index % 3 == 0:
            db.add(row(SKUCodeAlias, code=f"OLD-TO-{index + 10}", sku_id=product.id, replaced_at=AT,
                       replaced_by=HEAD, source="matrix"))
            db.add(row(ProductTagAssignment, sku_id=product.id, tag_id="doc-tag-season"))
        if index % 4 == 0:
            db.add(row(ProductTagAssignment, sku_id=product.id, tag_id="doc-tag-sample"))
        db.add(row(SiteProduct, sku_id=product.id, published=product.status == "active" and index % 3 != 0,
                   slug=f"tihiy-oves-{index + 1}", title=product.name, photos=[photos[product.id]],
                   description=f"Перекус из линейки «{BRAND}». Удобная порция для работы, прогулки или поездки.",
                   updated_by=HEAD))
        db.add(row(SiteProductCategory, sku_id=product.id, category_id=f"doc-category-{categories.index(product.category)}"))
        if product.id != "no-cost":
            for version, age in ((1, 160), (2, 40)):
                value = int(product.cost) - (6 if version == 1 else 0)
                db.add(row(ProductCostVersion, sku_id=product.id, version=version, effective_on=TODAY-timedelta(days=age),
                           state="confirmed", unit="шт.", unit_cost=value, source_ref=f"Калькуляция «{BRAND}», версия {version}",
                           lines=[], snapshot={}, request_key=f"doc-cost-{index}-{version}", request_hash="fixture", created_by=HEAD))
        if index % 5 == 0:
            db.add(row(QualityDocument, sku_id=product.id, kind="declaration", number=f"ДОК-ТO-{index + 10}",
                       valid_from=TODAY-timedelta(days=90), valid_until=TODAY+timedelta(days=15+index), file_ref=""))
    db.add(row(ImportBatch, stream="catalog:xlsx-staging", source_key="doc-collection-2026",
               payload_hash="fixture", payload={"result": {"created": 30, "updated": 10}},
               row_count=40, created_at=AT-timedelta(days=5)))
    from apps.api.stream_models import StreamDefinition
    db.add(row(StreamDefinition, id="doc-local-catalog", template_key="local.catalog", account_scope="local",
               name="Каталог · ручная сверка", import_stream="catalog:csv"))
    db.add(row(ImportBatch, stream="catalog:csv", source_key="Осенняя линейка · 2026",
               payload_hash="doc-autumn-catalog", payload={"result": {"created": 12, "updated": 6}},
               row_count=18, created_at=AT-timedelta(days=5)))
    db.flush()
    return products, photos


def add_fact(db, provider, kind, key, external, day, category, **fields):
    raw = fields.pop("raw", {})
    payload_hash = "doc-seed"
    if provider == "ym" and kind == "sales":
        from apps.api.services.marketplace_work import digest
        from apps.api.services.yandex_market import SALES_NORMALIZER_VERSION, sales_records
        returned = category == "return"
        raw.update({"_sheet": "returned" if returned else "delivered",
                    "_campaign_id": "doc-ym", "orderId": key, "yourSku": external,
                    ("returnWarehouseOrScAcceptDate" if returned else "deliveryDate"): str(day),
                    ("returnedCount" if returned else "deliveredCount"): fields["quantity"],
                    ("returnPriceSumWithVatAndDiscounts" if returned else "deliveredPriceSumWithVatAndDiscounts"): fields["amount"]})
        key, record, _ = next(sales_records([raw], day, day))
        sign = -1 if returned else 1
        fields.update(amount=record["amount"] * sign, quantity=record["quantity"] * sign,
                      normalizer_version=SALES_NORMALIZER_VERSION)
        payload_hash = digest(raw)
    db.add(row(MarketplaceFact, account_id=provider, kind=kind, source_id=key, day=day, external_sku=external,
               category=category, payload_hash=payload_hash, job_id=f"{provider}-{kind}", raw=raw, **fields))


def seed_trade(db, products):
    rng = Random(28112026)
    offers = list(db.scalars(select(MarketplaceOffer).where(MarketplaceOffer.sku_id.is_not(None))
                             .order_by(MarketplaceOffer.account_id, MarketplaceOffer.sku_id)))
    by_id = {product.id: product for product in products}
    finance_totals = {}
    from apps.api.services.marketplace_analytics_data import external_key
    stocks = {(stock.account_id, stock.offer_key, stock.day): stock for stock in db.scalars(select(MarketplaceStockDay))}
    stockout_examples = {"issues", "bulk-13", "no-ads"}
    for fact in list(db.scalars(select(MarketplaceFact).where(MarketplaceFact.kind == "stocks"))):
        db.delete(fact)
    for fact in db.scalars(select(MarketplaceFact).where(MarketplaceFact.kind == "sales", MarketplaceFact.amount.is_(None))):
        fact.amount = fact.quantity * 185
    end = TODAY-timedelta(days=1)
    period = {"start": str(end-timedelta(days=29)), "end": str(end)}
    past = {"start": str(end-timedelta(days=59)), "end": str(end-timedelta(days=30))}
    for fact in db.scalars(select(MarketplaceFact).where(MarketplaceFact.kind == "funnel", MarketplaceFact.day == end)):
        current = {**fact.raw["selected"], "period": period, "viewCount": 3600,
                   "buyoutCount": int(fact.raw["selected"]["orderCount"] * .82)}
        previous = {**fact.raw["past"], "period": past, "viewCount": 3500, "buyoutCount": 80}
        fact.raw = {**fact.raw, "selected": current, "past": previous}
    for number, offer in enumerate(offers):
        p, external = offer.account_id, offer.external_sku
        product = by_id[offer.sku_id]
        list_price, cost = int(product.price), int(product.cost)
        for offset in range(150, 0, -1):
            day = TODAY - timedelta(days=offset)
            price = (list_price + (0, 45, -35, 60)[min(3, (offset-1)//28)]
                     if product.id == "clean" and p == "wb" else list_price)
            out = product.id in stockout_examples and offset < 4
            units = 0 if out or product.status in ("archived", "draft") else rng.randrange(1, 10)
            if offset <= 2:
                units //= 3
            if day.weekday() in (5, 6) and units:
                units += 2
            if product.id == "clean" and p == "wb":
                # A sizeable deviation with 28 days of varied, complete history.
                if offset == 4:
                    units = 48
                elif offset > 4:
                    units = 7 + (offset % 5)
            returns = int(units >= 4 and (number+offset) % 13 == 0)
            orders = units + rng.randrange(0, 4) if units else 0
            revenue = price * (units - returns)
            ads = units * 11 if product.id != "no-ads" and (number + offset // 7) % 3 == 0 else 0
            mask = sum(BITS.values()) if offset >= 3 else sum(BITS[key] for key in ("orders", "orders_units", "units", "revenue_operational"))
            row_metrics = dict(orders=orders, orders_units=orders, units=units, returns=returns, returns_amount=returns*price,
                               revenue=revenue, revenue_operational=revenue, commission=revenue*13//100,
                               logistics=units*35, storage=4, acquiring=revenue//50, ads=ads, other_mp_costs=0,
                               cogs=(units-returns)*cost if cost else None,
                               profit_known=revenue*85//100 - units*35 - ads - (units-returns)*cost if cost else None)
            if not cost:
                mask &= ~(BITS["cogs"] | BITS["profit_known"])
            db.add(row(FactSKUDay, account_id=p, provider=p, day=day, sku_id=product.id, offer=external,
                       grain="offer", complete_mask=mask, seller_units=units, seller_amount=revenue,
                       buyer_amount=revenue, **row_metrics))
            finance_totals[p, day] = finance_totals.get((p, day), 0) + revenue
            if offset <= 45 or product.id == "clean" and p == "wb":
                historical_stock = max(4, product.stock // 3) if not out and product.status == "active" else 0
                db.add(row(SalesDay, sku_id=product.id, channel=p,
                           account=p, day=day, units=units,
                           stock=historical_stock, revenue=revenue, ad_spend=ads))
                key = f"doc-{external}-{day}"
                warehouse = ("Коледино", "Казань", "Екатеринбург", "Ростов-на-Дону")[(offset+number) % 4]
                add_fact(db, p, "orders", key, external, day, "ordered", quantity=orders, warehouse=warehouse,
                         raw={"regionName": warehouse, "cluster_to": warehouse,
                              "countryName": "Россия", "oblastOkrugName": "Центральный федеральный округ"})
                if units:
                    add_fact(db, p, "sales", key, external, day, "sale", quantity=units, warehouse=warehouse, amount=price*units,
                             raw={"priceWithDisc": price, "finishedPrice": price-20-(offset//7)%3*25,
                                  "forPay": price*units*85//100, "regionName": warehouse,
                                  "countryName": "Россия", "oblastOkrugName": "Центральный федеральный округ",
                                  "warehouseName": warehouse, "warehouseType": "Склад WB" if p == "wb" else ""})
                if returns:
                    add_fact(db, p, "sales", key+"-return", external, day, "return", quantity=returns, amount=returns*price)
                stockout_example = offset <= 28 and product.id in stockout_examples
                if stockout_example or offset <= 14 and number % 3 == 0:
                    offer_key = external_key(p, offer, external)
                    known = stocks.get((p, offer_key, day))
                    in_stock = not out and product.status not in ("archived", "draft")
                    stock_end = max(4, product.stock) if in_stock else 0
                    if known is None:
                        known = row(MarketplaceStockDay, account_id=p, provider=p, sku_id=product.id,
                                    offer_key=offer_key, day=day, stock_end=stock_end, in_stock=in_stock)
                        stocks[p, offer_key, day] = known
                        db.add(known)
                    elif stockout_example:
                        known.stock_end, known.in_stock = stock_end, in_stock
            if p == "ym" and offset > 45:
                key = f"doc-{external}-{day}"
                if units:
                    add_fact(db, p, "sales", key, external, day, "sale", quantity=units, amount=price*units)
                if returns:
                    add_fact(db, p, "sales", key+"-return", external, day, "return", quantity=returns, amount=price*returns)
            if offset >= 3 and units and p in ("wb", "ozon"):
                turnover = units * price
                commission = turnover * 13 // 100
                delivery = units * 35
                if p == "wb":
                    raw = {"nmId": int(external), "docTypeName": "Продажа", "sellerOperName": "Продажа",
                           "quantity": units, "retailPriceWithDisc": price, "forPay": turnover-commission,
                           "acquiringFee": turnover//50, "deliveryService": delivery, "paidStorage": 4,
                           "deduction": ads, "bonusTypeName": "Продвижение"}
                else:
                    raw = {"total_amount": {"amount": turnover-commission-delivery}, "posting": {"products": [{
                        "sku": int(external), "quantity": units,
                        "commission": {"sale_amount": {"amount": turnover}, "sale_commission": {"amount": -commission}},
                        "delivery": {"services": [{"type_id": 67, "accrued": {"amount": -delivery}}]},
                    }]}}
                add_fact(db, p, "finance", f"doc-accrual-{external}-{day}", external, day, "sale",
                         amount=turnover, quantity=units, raw=raw)
                if returns:
                    refund = price * returns
                    restored_commission = refund * 13 // 100
                    if p == "wb":
                        returned = {"nmId": int(external), "docTypeName": "Возврат", "sellerOperName": "Возврат",
                                    "quantity": returns, "retailPriceWithDisc": price, "forPay": refund-restored_commission}
                    else:
                        returned = {"total_amount": {"amount": -refund+restored_commission}, "posting": {"products": [{
                            "sku": int(external), "quantity": returns,
                            "commission": {"sale_amount": {"amount": -refund},
                                           "sale_commission": {"amount": restored_commission}},
                        }]}}
                    add_fact(db, p, "finance", f"doc-accrual-return-{external}-{day}", external, day, "return",
                             amount=-refund, quantity=-returns, raw=returned)
        available = (0 if product.id in stockout_examples or (ux4_profile and product.id == "doc-bundle" and p == "wb") else
                     4 + number % 14 if product.id in LOW_STOCK else
                     min(420, product.stock + number % 35))
        warehouses = {
            "wb": ("Коледино", "Электросталь"),
            "ozon": ("Казань", "Екатеринбург"),
            "ym": ("Ростов-на-Дону", "Софьино"),
        }
        for index, warehouse in enumerate(warehouses[p]):
            quantity = available // 3 if index else available - available // 3
            category = "available_stock_count" if p == "ozon" else "quantity"
            add_fact(db, p, "stocks", f"doc-stock-{external}-{index}", external, end, category,
                     quantity=quantity, warehouse=warehouse,
                     raw={"cluster_name": warehouse, "warehouse_name": warehouse,
                          "ads_cluster": (1 + number % 5) / (index + 1),
                          "transit_stock_count": 24 if number % 9 == 0 and index == 0 else 0,
                          "turnover_grade_cluster": "DEFICIT" if product.id in LOW_STOCK else "ACTUAL"})
        for offset in (1, 7, 14, 21, 28):
            day = TODAY-timedelta(days=offset)
            add_fact(db, p, "prices", f"doc-{external}-{day}", external, day, "prices", amount=list_price-offset%3*15,
                     raw={"sizes": [{"price": list_price}], "discount": 5 + offset % 9})
        if p == "wb" and number % 4 == 0:
            for offset in (1, 7, 14, 21, 28):
                day = TODAY-timedelta(days=offset)
                window = period if offset == 1 else {"start": str(day-timedelta(days=6)), "end": str(day)}
                funnel = {"period": window, "viewCount": 3500+number*17, "openCount": 463+number*3,
                          "cartCount": 74+number, "orderCount": 45+number, "buyoutCount": 33+number}
                add_fact(db, p, "funnel", f"doc-{external}-{day}", external, day, "week",
                         raw={"selected": funnel, "past": {**funnel, "period": past, "openCount": 540},
                              "product": {"productRating": 4.7}})
            from apps.api.services import wb_funnel_days
            days = [{"date": str(TODAY-timedelta(days=i)), "orderCount": 23+i%5, "orderSum": (23+i%5)*price,
                     "openCount": 220+i%9*8, "cartCount": 56+i%9, "buyoutCount": 16+i%5, "buyoutSum": (16+i%5)*price}
                    for i in range(30, 0, -1)]
            wb_funnel_days.capture(db, row(MarketplaceJob, id="doc-daily-funnel", account_id="wb", kind="funnel_days",
                since=TODAY-timedelta(days=30), until=end), [{"product": {"nmId": int(external)}, "history": days}])
            for offset in (1, 4, 8, 15, 22) if product.id != "no-ads" else ():
                add_fact(db, p, "ads", f"doc-{external}-{offset}", external, TODAY-timedelta(days=offset), "42",
                         quantity=14, amount=345, raw={"advertId": 42, "campaign_name": "Гранола — поиск",
                                                       "views": 7600, "clicks": 340, "orders": 14, "sum_price": 3420})
    for (provider, day), revenue in finance_totals.items():
        # All amounts are attributed to offers. A zero provider row marks loaded fields.
        db.add(row(FactSKUDay, account_id=provider, provider=provider, day=day, offer="", grain="provider",
                   complete_mask=sum(BITS.values()) if (TODAY-day).days >= 3 else
                   sum(BITS[key] for key in ("orders", "orders_units", "units", "revenue_operational")),
                   **dict.fromkeys(BITS, 0)))
        if provider == "ym" and (TODAY-day).days >= 3:
            add_fact(db, provider, "finance", f"doc-fin-{day}", "", day, "sale", amount=revenue,
                     raw={"docTypeName": "Продажа", "sellerOperName": "Продажа", "quantity": 1,
                          "retailPriceWithDisc": revenue, "forPay": revenue*85//100,
                          "total_amount": {"amount": revenue*85//100},
                          "posting": {"products": [{"sku": 4, "quantity": 1,
                          "commission": {"sale_amount": {"amount": revenue}, "sale_commission": {"amount": -(revenue*15//100)}}}]}})
    for p in PROVIDERS:
        channel_offers = [offer for offer in offers if offer.account_id == p]
        for offset in range(2, 94):
            stock_rows = []
            for offer in channel_offers:
                product = by_id[offer.sku_id]
                quantity = min(420, product.stock + (offset * 7) % 31) if product.stock else 0
                if product.id in stockout_examples and offset < 4:
                    quantity = 0
                if product.id == "bulk-3" and offset > 30 and offset % 32 in (0, 1, 2):
                    quantity = 0
                stock_rows.append({"kind": "stocks", "sku": offer.external_sku, "quantity": quantity})
            db.add(row(MarketplaceSnapshot, account_id=p, kind="stocks",
                       job_id=f"doc-stock-capture-{p}-{offset}", captured_at=AT-timedelta(days=offset),
                       payload={"rows": stock_rows}))
        for kind in ("orders", "sales", "finance", "stocks"):
            db.add(row(MarketplaceJob, id=f"doc-source-{p}-{kind}", account_id=p, stream_id=f"doc-finished-{p}-{kind}",
                       kind=kind, status="done", since=TODAY-timedelta(days=150),
                       until=TODAY-timedelta(days=3 if kind == "finance" else 1), next_attempt_at=AT))
        add_fact(db, p, "promos", "doc-promo", "", TODAY-timedelta(days=1), "calendar",
                 raw={"name": "Неделя полезных перекусов", "startDateTime": (AT-timedelta(days=2)).isoformat(),
                      "endDateTime": (AT+timedelta(days=5)).isoformat()})
    for index, category in enumerate(("expiring_stock_count", "waiting_docs_stock_count", "available_stock_count")):
        add_fact(db, "ozon", "stocks", f"doc-stuck-{index}", "4", end, category,
                 quantity=18+index*12, warehouse="Казань", raw={"warehouse_name": "Казань · РФЦ"})
    for offset in (1, 4, 8, 15, 22):
        add_fact(db, "ozon", "ozon_ads_daily", f"doc-ozon-ads-{offset}", "4", TODAY-timedelta(days=offset), "318",
                 quantity=14, amount=880, raw={"views": 5400, "clicks": 196, "orders": 14, "sales": 5320})
    add_fact(db, "ozon", "ozon_ads_campaigns", "doc-ozon-campaign", "", end, "318",
             raw={"title": "Перекусы · полка Ozon", "budget": "24000"})
    from apps.api.services import yandex_analytics
    account = db.get(MarketplaceAccount, "ym")
    yandex_analytics.capture(db, row(MarketplaceJob, id="doc-market-bank", account_id="ym", kind="payments",
        since=TODAY-timedelta(days=30), until=end), account, [{"_sheet": "report_available"}, *[
        {"transactionId": str(700+i), "transactionDate": d.strftime("%d.%m.%Y")+" 11:20",
         "bankOrderDate": d.strftime("%d.%m.%Y"), "bankOrderId": 419+i, "bankSum": 33700+i*1690,
         "transactionSum": 33700+i*1690, "transactionType": "Amount withheld",
         "transactionSource": "Payment for Market services", "paymentStatus": "Will be withheld from buyer payments"}
        for i, d in enumerate(TODAY-timedelta(days=8+n*4) for n in range(3))]])
    if ux4_profile:
        add_fact(db, "ym", "payments", "doc-bank-order-due", "", TODAY, "payment", amount=18950,
                 raw={"bankOrderId": 431, "bankOrderDate": str(TODAY), "bankSum": "18950",
                      "transactionType": "PAYMENT", "paymentStatus": "Will be transferred in accordance with payout schedule"})
    add_fact(db, "wb", "reviews", "doc-unanswered-review", "1", TODAY-timedelta(days=1), "review",
             quantity=3, raw={"text": "После перевозки шов пачки разошёлся.", "state": "none"})
    add_fact(db, "wb", "questions", "doc-unanswered-question", "2", TODAY-timedelta(days=1), "waiting",
             raw={"text": "Сколько пачек арахиса в коробке?", "state": "none"})
    for i, offer in enumerate(offers[:9]):
        for kind in ("reviews", "questions"):
            answered = i % 2 == 0
            body = "Гранола хрустит, и ягоды не слишком кислые." if kind == "reviews" else "Сколько батончиков в коробке?"
            add_fact(db, offer.account_id, kind, f"doc-{kind}-{i}", offer.external_sku, TODAY-timedelta(days=2+i),
                     "review" if kind == "reviews" else "waiting", quantity=4+i%2,
                     raw={"text": body, "state": "published" if answered else "none",
                          **({"answer": {"text": "Спасибо! В коробке 12 штук."}} if answered else {})})


def seed_streams(db):
    from apps.api.services.marketplace_work import CONTRACTS

    accounts = {a.provider: a for a in db.scalars(select(MarketplaceAccount))}
    existing = {(s.account_id, s.kind): s for s in db.scalars(select(MarketplaceStream))}
    for provider, account in accounts.items():
        account.account_key = "1" if provider == "ym" else "one"
        account.label = PROVIDERS[provider] + " · Тихий овёс"
    pairs = set(CONTRACTS) | {(provider, kind) for provider in accounts for kind in
                              ("sales", "orders", "stocks", "finance", "ads", "reviews", "prices", "funnel", "payments")}
    for provider, kind in sorted(pairs):
        if provider not in accounts:
            continue
        account = accounts[provider]
        stream = existing.get((account.id, kind))
        if stream is None:
            stream = row(MarketplaceStream, id=f"doc-{provider}-{kind}", account_id=account.id,
                         kind=kind, interval_minutes=120)
            db.add(stream)
        stream.enabled = (provider, kind) not in {("ozon", "reviews"), ("ozon", "questions")}
        stream.last_success_at = AT-timedelta(minutes=42) if stream.enabled else None
        stream.next_run_at = AT+timedelta(minutes=78)
        if (provider, kind) == ("wb", "finance"):
            stream.last_success_at = AT-timedelta(days=3)
            stream.next_request_at = AT+timedelta(minutes=110)
            db.add(row(MarketplaceJob, id="doc-wb-throttle", account_id=account.id, stream_id=stream.id, kind=kind,
                       since=TODAY-timedelta(days=30), until=TODAY, status="retry", next_attempt_at=stream.next_request_at,
                       error="Лимит площадки", result={"failure_kind": "rate_limit"}))
        if (provider, kind) == ("ym", "prices"):
            stream.error, stream.error_since = "Не совпал формат дневного файла", AT-timedelta(minutes=10)
        if (provider, kind) == ("wb", "search_queries"):
            stream.enabled = False
        if (provider, kind) == ("wb", "funnel_days"):
            stream.last_success_at = None
    db.add(row(FinancialLinkedSource, name="Учёт сырья и упаковки", url="https://docs.google.com/spreadsheets/d/doc-fixture",
               document_id="doc-fixture", owner_subject=HEAD, owner_roles=["head"],
               configuration={"private": False}, enabled=True, initial_accepted_at=AT-timedelta(days=4),
               last_success_at=AT-timedelta(hours=2), next_run_at=AT+timedelta(hours=4)))


def seed_people(db):
    from apps.api.automation_models import Automation, AutomationRun, CompanyTaskType
    from apps.api.custom_models import CustomField
    from apps.api.platform_models import PlatformIntegrationOwner

    db.add(PlatformIntegrationOwner(tenant_id=TENANT, employee_id="doc-admin", version=1))

    db.add(row(CompanyTaskType, code="doc_warehousing", name="Сверка поставки", role="logistician",
               priority="high", due_days=2, checklist=["Сверить накладную", "Проверить упаковку"],
               created_by=HEAD))
    db.add(row(Automation, id="doc-automation", name="Срочная задача руководителю", trigger="task.created",
               conditions=[{"field": "priority", "op": "eq", "value": "high"}],
               actions=[{"type": "notify", "roles": ["head"], "text": "Срочная задача: {title}"}],
               run_count=3, last_run_at=AT-timedelta(hours=1), created_by=HEAD))
    db.add(row(AutomationRun, automation_id="doc-automation", event_key="task:doc-task-0", status="done",
               detail={"notified": ["head"]}))
    db.add(row(OutboxEvent, event_type="task.created", payload={"id": "doc-task-0", "priority": "high"},
               processed_at=AT-timedelta(hours=2)))
    digest = hash_password(PASSWORD)
    sections = ("shell", "home", "tasks", "products", "sales", "finance", "supply", "new-products",
                "team", "tables", "reports", "factory", "editor", "feedback", "autopilot", "settings", "insights")
    for slug, role, name in STAFF:
        identity = "doc-" + slug
        subject = "local:" + identity
        db.add(row(Employee, id=identity, subject=subject, name=name, roles=[role]))
        if slug in ("head", "manager", "designer", "admin"):
            db.add(row(LocalAccount, id=identity, login=identity, roles=[role], password_hash=digest))
            db.add(row(PlatformUserPrefs, subject=subject, prefs={
                "theme": "light", "reduced_motion": True, "onboarding": {"dismissed": True},
                "help_progress": {f"{screen}-v{version}": "skipped" for screen in sections for version in (1, 2)},
            }))
    tasks = [
        ("Сверить поставку арахиса", "head", "open", -2, "in_review"),
        ("Подготовить карточку гранолы с малиной", "designer", "in_progress", 1, "none"),
        ("Проверить выкладку набора «В поход»", "marketplace_manager", "in_progress", 0, "none"),
        ("Получить образцы пастилы", "buyer", "waiting", 3, "none"),
        ("Уточнить этикетку поставки", "logistician", "open", 2, "none"),
        ("Сверить прошлую выплату", "finance", "done", -1, "approved"),
        ("Заказать старую упаковку", "buyer", "cancelled", -5, "none"),
    ]
    for i, (title, role, state, due, approval) in enumerate(tasks):
        slug = next(slug for slug, name, _ in STAFF if name == role)
        db.add(row(Task, id=f"doc-task-{i}", title=title, role=role, assignee_id="doc-"+slug,
                   status=state, priority="high" if i < 2 else "normal", due_at=AT+timedelta(days=due),
                   created_at=AT-timedelta(days=i+2), approval_state=approval))
    db.add(row(LocalAccount, id="doc-inactive", login="doc-inactive", roles=["viewer"], active=False))
    db.add(row(TaskApproval, id="doc-approval", task_id="doc-task-0", round_no=1, step_order=1,
               approver_role="head", label="Проверка срока поставки", status="pending",
               requested_by="local:doc-manager", requested_role="marketplace_manager"))
    db.add(row(Notification, kind="task", object_ref="doc-task-0", role="head", subject=HEAD,
               title="Поставка арахиса ждёт согласования", created_at=AT))
    db.add(row(WorkspaceProcess, id="doc-process", title="Вывести новый вкус на витрину", owner_role="marketplace_manager",
               purpose="Согласовать карточку от образца до публикации", trigger="Образец приняли",
               steps=[{"key": "label", "title": "Проверить описание", "role": "designer",
                       "days": 2, "result_required": True}], author=HEAD))
    db.flush()
    run = processes_v2.launch(db, {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}, "doc-process",
                             processes_v2.RunInput(version=1, title="Гранола с черникой", start_on=TODAY))
    db.get(Task, run.steps[0]["task_id"]).assignee_id = "doc-designer"
    db.add(row(KnowledgeDocument, id="doc-knowledge", code="packing", access_roles=["head", "designer", "marketplace_manager"],
               current_version_id="doc-knowledge-v1", archived=False))
    db.add(row(KnowledgeVersion, id="doc-knowledge-v1", document_id="doc-knowledge", revision=1,
               title="Приёмка и маркировка гранолы", owner="Кирилл Морозов", source_ref="manual:warehouse",
               effective_from=TODAY-timedelta(days=47), review_on=TODAY-timedelta(days=3),
               access_roles=["head", "designer", "marketplace_manager"], sections=[{"key": "packing", "title": "Проверка партии",
               "text": "Сверьте вес, целостность пакета и дату на этикетке."}], content_hash="doc-revision-1", creator=HEAD))
    db.add(row(GroupChat, id="doc-chat", title="Запуск линии без сахара", owner_id="doc-head", creator=HEAD,
               request_key="doc-chat-seed", request_hash="doc-chat", seq=3))
    for index, (slug, _, name) in enumerate(STAFF[:3], start=1):
        db.add(row(ChatMember, chat_id="doc-chat", employee_id=f"doc-{slug}"))
        db.add(row(ChatMessage, chat_id="doc-chat", actor=f"local:doc-{slug}", author_id=f"doc-{slug}",
                   author_label=name, seq=index, text=(
                       "Коллеги, сверим цены и состав до пятницы.",
                       "Цены по трём площадкам проверены.",
                       "Фото пастилы готовы к проверке. [Сверить поставку арахиса](/tasks/doc-task-0)",
                   )[index-1], request_key=f"doc-chat-{index}", request_hash=f"doc-chat-{index}"))
    db.add(row(Audit, actor=HEAD, action="platform.prefs.updated", detail={"theme": "light"}))
    db.add(row(Audit, actor=HEAD, action="role.policy_changed",
               detail={"code": "marketplace_manager", "label": "Менеджер маркетплейсов",
                       "operation": "updated", "added": ["reports.read"], "removed": [],
                       "before": {"grants": [], "denies": []},
                       "after": {"grants": ["reports.read"], "denies": []}}))
    db.add(row(CustomField, entity="product", key="pack_storage", label="Температура хранения",
               type="text", created_by=HEAD))
    db.add(row(CustomField, entity="task", key="invoice_number", label="Номер накладной",
               type="text", created_by=HEAD))
    from apps.api.calendar_models import BusinessCalendar
    db.add(row(BusinessCalendar, overrides=[
        {"date": str(TODAY + timedelta(days=3)), "working": False, "reason": "Инвентаризация склада"},
    ]))


def seed_supply(db, products):
    from apps.api.services import shipment_plans, supplier_sku_conditions

    actor = {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}
    # WB has sales and stock for these products. The linked Ozon accounts
    # have neither, and TO-155 has no supplier assignment.
    for account, label, sku_ids in (
        ("doc-ozon-main", "OZON · основной кабинет", ("no-cost", "no-ads")),
        ("doc-ozon-other", "OZON", ("no-ads",)),
    ):
        db.add(row(MarketplaceAccount, id=account, provider="ozon", account_key=account,
                   label=label, secret_ref="unused"))
        # Empty settlement days are covered even though the supply streams are missing.
        for offset in range(3, 151):
            db.add(row(FactSKUDay, account_id=account, provider="ozon", day=TODAY-timedelta(days=offset),
                       offer="", grain="provider", complete_mask=sum(BITS.values()), **dict.fromkeys(BITS, 0)))
        for index, sku_id in enumerate(sku_ids, start=1):
            db.add(row(MarketplaceOffer, id=f"{account}-{sku_id}", account_id=account,
                       external_sku=str(index), article=next(p.code for p in products if p.id == sku_id),
                       sku_id=sku_id, unit_factor=1, confirmed_by=HEAD))
    for index, name in enumerate(("Северные зёрна", "Ягодный берег", "Форма пакета", "Сухой фрукт")):
        db.add(row(Supplier, id=f"doc-supplier-{index}", name=name, country="Россия",
                   language="Русский", status="active", lead_days=5+index*3, moq=24*(index+1), pack_size=12))
    for index, state in enumerate(("draft", "approved", "in_transit", "received")):
        db.add(row(PurchaseOrder, id=f"doc-order-{index}", supplier_id=f"doc-supplier-{index}",
                   sku_id=("bulk-19", "clean", "bulk-1", "bulk-3")[index], quantity=120+index*60,
                   unit_cost=93+index*14, expected_on=TODAY+timedelta(days=(8, 5, 2, -1)[index]),
                   status=state, note="Фасовка по 12 штук", approved_by=HEAD if index else None))
    for index in (0, 1):
        db.add(row(Receipt, id=f"doc-receipt-{index}", order_id="doc-order-3", received=120, remaining=104 if index else 53, defective=4 if index else 0,
                   expires_on=TODAY+timedelta(days=24+index*65), lot=f"ТО-{301+index}",
                   note="Упаковка проверена" if not index else "Образец на проверке",
                   quarantined=bool(index), quarantine_reason="Расхождение веса" if index else ""))
    midnight = datetime.combine(TODAY, time.min, tzinfo=ZoneInfo("Europe/Moscow"))
    stock_received = max(AT - timedelta(hours=4), midnight)
    for offset in (9, 2, 0):
        snapshot = f"doc-stock-{offset}"
        db.add(row(WarehouseStockSnapshot, id=snapshot, as_of=TODAY-timedelta(days=offset), source="integration",
                   payload_hash=snapshot, row_count=2*len(products), total=sum(p.stock for p in products), author=HEAD,
                   created_at=stock_received-timedelta(days=offset)))
        for product in products:
            reserve = product.stock // 4
            for warehouse, quantity in (("Основной", product.stock - reserve), ("Резерв", reserve)):
                db.add(row(WarehouseStockRow, snapshot_id=snapshot, warehouse=warehouse,
                           code=product.code, name=product.name, quantity=quantity))
    db.add(row(OnecStockSettings, last_received_at=stock_received, warning_hours=24, task_hours=48))


    from apps.api.cost_models import LotCost
    from apps.api.supplier_sku_models import SKUProcurementParameter, SupplierSKUCondition
    from apps.api.workspace_models import InventoryIssue, Quote
    supplier_by_sku = {"issues": 0, "clean": 1, "bulk-1": 2, "bulk-3": 3}
    for index, product in enumerate(products):
        if product.status != "active" or product.id in ("doc-bundle", "doc-bundle-mix", "no-cost"):
            continue
        supplier_number = supplier_by_sku.get(product.id, index % 4)
        supplier = f"doc-supplier-{supplier_number}"
        pack = (12, 24, 12, 18)[supplier_number]
        lead = 5 + supplier_number * 2
        source = f"Договор №{101+supplier_number}"
        effective = TODAY - timedelta(days=35)
        condition = row(SupplierSKUCondition, id=f"doc-condition-{index}", sku_id=product.id, supplier_id=supplier,
                        version=1, supplier_version=1, sku_version=product.version, assignment="primary", state="active",
                        lead_days=lead, moq=pack*4, pack_units=pack, conditions="Доставка на склад ФФ, аванс 30 %",
                        source_ref=source, effective_on=effective, head_hash="",
                        created_at=AT, updated_at=AT)
        db.add(condition)
        supplier_sku_conditions.append(
            db, actor, condition, "create", str(uuid5(NAMESPACE_URL, condition.id)), "doc",
            None, {"id": product.id, "name": product.name}, {"id": supplier, "version": 1},
        )
        db.add(row(SKUProcurementParameter, sku_id=product.id, supplier_id=supplier,
                   unit_price=product.cost, production_days=lead-2, delivery_days=2, moq=pack*4,
                   pack_units=pack, shelf_life_days=180, safety_days=14, source_ref=source, effective_on=effective))
    for index, supplier in enumerate(("doc-supplier-0", "doc-supplier-1")):
        db.add(row(Quote, supplier_id=supplier, sku_id="clean", quantity=480, unit_price=96+index*7,
                   shipping=2400-index*300, duties=0, tax=0, certification=0, currency="RUB",
                   exchange_rate=1, rate_date=TODAY-timedelta(days=3), source=f"КП № {81+index}"))
    from apps.api.services import fulfillment
    from apps.api.warehouse_stock_models import FulfillmentDecision
    mapping = row(FulfillmentDecision, id="doc-ff-map", kind="article", code="FF-TO-152",
                  name="Арахис с морской солью, ящик", confidence="high", status="pending",
                  explanation="Код на коробе совпадает с первой поставкой",
                  source="Накладная №114", proposal=fulfillment.Proposal(sku_id="clean", factor=12).model_dump(mode="json"))
    db.add(mapping)
    fulfillment.record_change(db, actor, mapping, None)
    db.add(row(InventoryIssue, reference="ТО-ВЫД-118", sku_id="bulk-3", quantity=12,
               purpose="Дегустация и проверка упаковки", actor=HEAD,
               allocations=[{"receipt_id": "doc-receipt-0", "lot": "ТО-301",
                             "expires_on": str(TODAY+timedelta(days=24)), "quantity": 12}]))
    db.add(row(LotCost, receipt_id="doc-receipt-0", effective_on=TODAY-timedelta(days=4),
               base_cost_source="Счёт Северные зёрна", charges=[], basis={}, calculation={},
               unit_cost=110, total_cost=13200, creator=HEAD))
    shipment_plans.save(db, actor, "create", shipment_plans.PlanInput(
        sku_id="clean", sku_version=db.get(SKU, "clean").version, channel="WB",
        account_label="WB · " + BRAND, origin_label="Склад ФФ · Основной", destination_label="Коледино",
        planned_on=TODAY+timedelta(days=5), planned_units=120, source_ref="План №41",
        source_note="Четыре короба по 30 штук", idempotency_key=uuid5(NAMESPACE_URL, "doc-shipment"),
    ).model_dump(mode="json"))

def month_before(offset):
    month = TODAY.replace(day=1)
    for _ in range(offset):
        month = (month-timedelta(days=1)).replace(day=1)
    return month


def seed_money(db):
    from apps.api.services import payout_register_v2, payouts_v2
    from apps.api.unit_sync_models import FFNorm

    actor = {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}
    db.add(row(CashPayrollGrant, subject_hash=sha256(HEAD.encode()).hexdigest(),
               source_ref="Распределение доступа учебной компании"))
    db.add(row(CashCategory, code="packaging_extra", name="Материалы для упаковки",
               kind="opex", direction="out", pnl_code="opex"))
    db.add(row(CashCategory, code="packaging_supplies", name="Упаковочные материалы",
               kind="opex", direction="out", pnl_code="opex"))
    db.add(row(CashRule, match_text="Форма пакета", category_code="services", kind="opex"))
    periods = [item for item in payouts_v2.overview(db, actor)["items"]
               if item["closed"] and Decimal(item["amount"]) > 3000]
    settled = periods[:2] + [
        item for item in periods[2:] if date.fromisoformat(item["until"]) < month_before(1)
    ]
    for i, (reference, item) in enumerate(payout_register_v2.period_references(db, TENANT, settled)):
        amount = Decimal(item["amount"]) - (Decimal("1475.50") if i == 1 else Decimal(0))
        received_on = min(date.fromisoformat(item["until"])+timedelta(days=1), TODAY)
        payout_register_v2.receive(db, actor, item["provider"], reference, payout_register_v2.Received(
            amount=amount, received_on=received_on,
            bank_account="Расчётный счёт «Тихий овёс»", document=f"Учебная выписка №{36+i}",
            note="Удержание в выписке выше ожидаемого" if i == 1 else "Суммы сверены по реестру",
            idempotency_key=str(uuid5(NAMESPACE_URL, f"doc-payout-{i}")),
        ))
        from apps.api.payout_reconciliation_models import BankReceipt
        receipt = db.scalar(select(BankReceipt).where(BankReceipt.tenant_id == TENANT,
            BankReceipt.idempotency_key == str(uuid5(NAMESPACE_URL, f"doc-payout-{i}"))))
        db.add(row(OpexEntry, day=received_on, period=received_on.replace(day=1),
                   account="main", direction="in", kind="marketplace_income",
                   category="Поступления", category_code="income", counterparty=item["name"],
                   amount=amount, note="Выплата площадки по учебной выписке",
                   links={"receipt_id": receipt.id, "marketplace_account_id": item["account_id"]},
                   created_by=HEAD, source_key=f"doc-bank-payout-{i}"))
    for month in (month_before(0), month_before(1), month_before(2)):
        for index, identity in enumerate(("issues", "clean", "ozon-only", "ym-only")):
            db.add(row(FFNorm, sku_id=identity, month=month, actual=15+index*2, normative=16+index*2,
                       source_id="doc-ff", run_id="doc-ff-current", identity_key=f"{month}-{identity}", revision=1,
                       basis={"source_ref": "Склад ФФ · нормы упаковки"}))
    db.add(row(CashAccount, code="main", name="Расчётный счёт «Тихий овёс»", opening_on=month_before(4),
               opening_balance=210400))
    for offset in range(4):
        month = month_before(offset)
        for index, (category, code, counterparty, amount) in enumerate((
            ("Аренда", "rent", "Склад «Сосна»", 57000), ("Услуги", "services", "Форма пакета", 26800),
            ("Реклама", "ads", "Городские завтраки", 42000), ("Сырьё", "production", "Северные зёрна", 119000),
        )):
            db.add(row(OpexEntry, day=min(month+timedelta(days=index*3), TODAY), period=month,
                       category=category, category_code=code, counterparty=counterparty, amount=amount+offset*2150,
                       account="main", kind="cogs_payment" if index == 3 else "opex",
                       note="Плановая закупка" if index == 3 else "По счёту поставщика",
                       created_by=HEAD, source_key=f"doc-money-{offset}-{index}"))
            db.add(row(CashMonthlyPlan, period=month, amount=amount+5000, category_code=code, category=category,
                       kind="opex", source_key=f"doc-plan-{offset}-{index}", source={"type": "manual"}, issues=[]))
    db.add(row(OpexEntry, id="doc-ad-expense", day=TODAY-timedelta(days=2), period=month_before(0), category="Реклама",
               category_code="ads", kind="opex", amount=8500, counterparty="Городские завтраки",
               account="main", note="Размещение Telegram", created_by=HEAD))
    from apps.api.expense_models import ExpenseRequest
    from apps.api.services import order_payments
    month = month_before(0)
    for i, title in enumerate(("Поддержка витрины", "Тара для снека", "Проверка пищевой ценности")):
        amount = 14000 + i*7200
        db.add(row(ExpenseRequest, title=title, counterparty="Форма пакета", amount=amount, pnl_code="opex",
                   status="confirmed" if i == 1 else "draft",
                   allocations=[{"month": str(month)[:7], "amount": str(amount)}],
                   payment_schedule=[{"due_on": str(TODAY+timedelta(days=2)), "label": "Аванс", "amount": str(amount)}],
                   source_note="Счёт поставщика", documents=[], created_by=HEAD))
    payment = dict(order_version=1, source_ref="Счёт П-114", source_note="Условия закупки арахиса")
    order_payments.save(db, actor, "doc-order-1", order_payments.TermsInput(
        **payment, version=0, idempotency_key=str(uuid5(NAMESPACE_URL, "doc-payment-terms")), stages=[
            {"stage_id": "advance", "label": "Аванс 30 %", "due_on": TODAY, "amount": "5778.00"},
            {"stage_id": "balance", "label": "После приёмки", "due_on": TODAY+timedelta(days=5), "amount": "13482.00"},
        ],
    ), "terms")
    order_payments.save(db, actor, "doc-order-1", order_payments.ActionInput(
        **payment, version=1, idempotency_key=str(uuid5(NAMESPACE_URL, "doc-payment-confirm")),
    ), "confirm")
    order_payments.save(db, actor, "doc-order-1", order_payments.PaymentInput(
        **payment, version=2, idempotency_key=str(uuid5(NAMESPACE_URL, "doc-payment-first")),
        stage_id="advance", paid_on=TODAY, amount="3000.00",
    ), "payment")
    db.flush()
    for offset in (0, 1, 2, 3, 6):
        month = month_before(offset)
        key = month.strftime("%Y-%m")
        book = row(PnlMonth, id=f"doc-pnl-{key}", month=month, status="review" if not offset else "draft",
                   settings={"tax_regime": "УСН", "vat_status": "not_payer",
                             "delivery_treatment": "journal_opex", "self_buyouts": "as_source"} if offset else {})
        db.add(book)
        db.flush()
        original = pnl.report(db, actor, key)
        amounts = {"sales": 2_145_300 + 18700*offset, "returns": 32300, "cogs": 735000, "marketplace_costs": 366000,
                   "compensation": 4800, "advertising": 135000, "company_opex": 154800, "fulfillment": 49000,
                   "delivery": 21300, "writeoffs": 2600, "depreciation": 7500, "interest": 5700, "taxes": 82000}
        for item in original["rows"]:
            code = item["code"]
            if code in ("sales", "returns") and item["auto"].get("amount") is not None:
                amounts[code] = Decimal(item["auto"]["amount"])
            # The older month in the default two-month comparison is incomplete.
            if offset not in (0, 2) or code in ("sales", "returns", "cogs", "company_opex", "advertising"):
                db.add(row(PnlManualLine, month_id=book.id, code=code, mode="replace",
                           amount=amounts.get(code, 0), source_note="Сводка за месяц · учебный учёт",
                           verified=bool(offset) or code != "cogs", source_proof=item["auto"].get("basis_hash"),
                           created_by=HEAD))
            if code in amounts:
                db.add(row(PnlBudgetLine, month_id=book.id, code=code, amount=amounts[code]*11//10, created_by=HEAD))
        if offset in (1, 3) and not (bank1_profile and month == date(2026, 11, 1)):
            db.flush()
            report = pnl.snapshot(pnl.report(db, actor, key))
            report["status"] = "closed"
            book.status = "closed"
            book.closed_snapshot = report
            db.add(row(PnlRevision, month_id=book.id, version=1, action="close", reason="Учебная сверка завершена",
                       snapshot=report, fingerprint=pnl.digest(report), created_by=HEAD))


def seed_source_review(db):
    from apps.api.finance_source_models import FinancialSourceRun
    from apps.api.services import finance_sources_review as review

    actor = {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}
    source = row(FinancialLinkedSource, id="doc-tonya", name="ТОНЯ ПП · учебный источник",
                 url="https://docs.google.com/spreadsheets/d/doc-tonya", document_id="doc-tonya",
                 owner_subject=HEAD, owner_roles=["head"], configuration={"private": True},
                 enabled=True, initial_accepted_at=AT-timedelta(days=1))
    db.add(source)
    db.flush()
    period = month_before(0).isoformat()
    plans = [{"account": "", "amount": amount, "kind": "opex", "category_code": "services",
              "direction": "out", "paid_on": None, "period": period, "planned": True,
              "source": {"sheet": "План затрат", "article_label": title, "line": line}}
             for line, (amount, title) in enumerate((("2100", "Материалы для выставки"), ("3200", "Подготовка упаковки")), 2)]
    baseline = review.build_preview(db, source, {"operations": plans})
    review.apply_rows(db, actor, source, baseline["rows"], {item["id"] for item in baseline["rows"]})
    parsed = {"operations": [{"account": "main", "amount": "4700", "category_code": "services",
                              "kind": "opex", "direction": "out", "period": period, "paid_on": str(TODAY),
                              "counterparty": "Учебный подрядчик", "note": "",
                              "source": {"sheet": "Затраты факт", "line": 2}}]}
    preview = review.build_preview(db, source, parsed)
    run = row(FinancialSourceRun, id="doc-tonya-run", job_id="doc-tonya-job", source_id=source.id,
              source_version=source.version, raw_hash="0"*64, content_hash=review.content_hash(parsed),
              preview_hash=preview["preview_hash"], summary=preview["summary"],
              snapshot={"rows": preview["rows"], "parsed": parsed, "configuration": source.configuration, "book": {}})
    db.add(run)
    source.latest_run_id = run.id
    selected = {item["id"] for item in preview["rows"] if item["selected_default"]}
    review.apply_rows(db, actor, source, preview["rows"], selected, automatic=True)


def seed_bank1(db):
    exercise = Path(__file__).with_name("fixtures") / "bank1-statement.txt"
    from apps.api.services.bank_statement_reader import read
    _, issues, sections = read(exercise.read_bytes())
    assert not issues and len(sections) == 2
    primary_number = next(iter(sections))
    main = db.scalar(select(CashAccount).where(CashAccount.tenant_id == TENANT, CashAccount.code == "main"))
    main.bank_number, main.bank_name, main.bank_bic, main.is_primary = primary_number, "Учебный банк", "000000001", True
    db.add(row(OpexEntry, account=main.code, day=date(2026, 11, 18), period=date(2026, 11, 1),
               direction="out", amount=Decimal("270.50"), category="Услуги", category_code="services",
               kind="opex", counterparty="Учебный подрядчик", created_by=HEAD,
               source_key="doc-bank1-tonya", source={"document": "doc-tonya"}))
    for provider, kind, amounts in (
        ("wb", "sales", (("2026-10-26", "101.11"), ("2026-11-02", "200.10"), ("2026-11-09", "300.15"))),
        ("ozon", "finance", (("2026-11-01", "400.30"), ("2026-11-16", "540.00"))),
    ):
        account = f"doc-bank1-{provider}"
        db.add(row(MarketplaceAccount, id=account, provider=provider, account_key="bank1",
                   label=f"{provider.upper()} · Учебная сверка", secret_ref="fixture"))
        db.add(row(MarketplaceJob, id=f"doc-bank1-{kind}", account_id=account, stream_id=f"doc-bank1-stream-{kind}",
                   kind=kind, status="done", since=date(2026, 10, 26), until=date(2026, 11, 30), next_attempt_at=AT))
        for day, amount in amounts:
            raw = {"forPay": amount} if provider == "wb" else {"total_amount": {"amount": amount}}
            add_fact(db, account, kind, account+day, "bank1", date.fromisoformat(day), "sale",
                     amount=Decimal(amount), quantity=1, raw=raw)
    add_fact(db, "ym", "payments", "doc-bank1-ym", "", date(2026, 11, 18), "payment", amount=Decimal("600.40"),
             raw={"bankOrderId": "BANK1-YM", "bankOrderDate": "2026-11-18", "bankSum": "600.40"})


def seed_committee(db):
    from apps.api.ai_job_models import IdeaResearchRun
    from apps.api.committee_models import CommitteeCase, CommitteeDecision, CommitteeItem, CommitteeMeeting, CommitteePolicy
    from apps.api.committee_schemas import Policy
    from apps.api.services import committee_material, committee_meetings

    actor = {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}
    policy = Policy(members=[{"employee_id": "doc-head", "chair": True}, {"employee_id": "doc-finance"},
                             {"employee_id": "doc-manager"}], secretary_id="doc-manager", quorum=3)
    db.add(row(CommitteePolicy, version=1, settings=policy.model_dump(mode="json"), author=HEAD))
    source = "https://quiet-oats.example/assortment/prices"
    for index, (state, days) in enumerate((("scheduled", 3), ("closed", -5)), start=1):
        idea = db.get(Idea, f"doc-idea-{index}")
        idea.committee_managed = True
        idea.status = "committee" if state == "scheduled" else "draft"
        research = row(IdeaResearchRun, id=f"doc-market-{index}", idea_id=idea.id, idea_version=idea.version,
                       job_id=f"doc-market-job-{index}", requested_by=HEAD, status="done", finance=True,
                       snapshot={"title": idea.title},
                       sources=[{"url": source, "title": "Учебная выборка цен"}],
                       report={
                           "summary": "Сравнили фасовки гранолы на полке завтраков.",
                           "market": {"summary": "На полке преобладают пачки от 250 до 330 г."},
                           "shelf_price": {"low_rub": 250, "high_rub": 440, "typical_rub": 320, "source_urls": [source]},
                           "competitors": [{"name": "Гранола ягодная", "marketplace": "wb",
                                            "price_rub": 310, "weight": "290 г", "source_url": source}],
                           "economics": {"lines": [{"kind": "raw", "label": "Сырьё", "amount_rub": 103, "basis": "our_data"}]},
                           "risks": [{"kind": "labeling", "text": "Сверить срок годности на этикетке"}],
                           "verdict": {"decision": "check", "reason": "Проверить спрос в небольшой партии"},
                           "opened_pages": [{"url": source, "title": "Учебная выборка цен"}],
                       }, finished_at=AT-timedelta(days=8))
        reviews = {
            "market": {"research_ref": research.id, "expected_version": 1, "request_key": f"doc-market-review-{index}",
                       "author": HEAD, "recorded_at": AT.isoformat(), "critical_blocker": False,
                       "conclusion": "Фасовки и цены сопоставимы.", "price_verified": True,
                       "risks": "Проверить стойкость маркировки", "packaging": "Дой-пак 300 г",
                       "cannibalization": "", "conflict_disclosure": ""},
            "finance": {"research_ref": research.id, "expected_version": 1, "request_key": f"doc-finance-review-{index}",
                        "author": "local:doc-finance", "recorded_at": AT.isoformat(),
                        "conclusion": "Цена партии подтверждена сметой.", "confirmed": True,
                        "scenarios": [{"channel": "wb", "scenario": "base", "seller_revenue": "370",
                                       "purchase": "145", "packaging": "12", "delivery": "25",
                                       "marketplace_fees": "46", "ads": "17", "returns": "5", "tax": "10",
                                       "fixed_cost": "3500", "basis": "Смета закупки №83"}]},
        }
        case = row(CommitteeCase, id=f"doc-committee-{index}", idea_id=idea.id, idea_version=idea.version,
                   state="scheduled" if state == "scheduled" else "decided", owner_id=HEAD,
                   research_ref=research.id, reviews=reviews, filter_result="pass",
                   admitted_at=AT-timedelta(days=8))
        start = (AT+timedelta(days=days)).replace(hour=10, minute=0)
        meeting = row(CommitteeMeeting, id=f"doc-meeting-{index}", state=state, starts_at=start,
                      ends_at=start+timedelta(hours=1), timezone="Europe/Moscow", extraordinary=False,
                      chair_subject=HEAD, secretary_subject="local:doc-manager", policy_version=1,
                      policy_snapshot=policy.model_dump(mode="json"))
        db.add_all([research, case, meeting])
        db.flush()
        snapshot = committee_material.build(db, idea, case, research)
        case.snapshot_id = snapshot.id
        item = row(CommitteeItem, id=f"doc-agenda-{index}", meeting_id=meeting.id, case_id=case.id,
                   snapshot_id=snapshot.id, position=1, round_no=1,
                   state="scheduled" if state == "scheduled" else "decided")
        db.add(item)
        db.flush()
        if state == "closed":
            db.add(row(CommitteeDecision, item_id=item.id, case_id=case.id, snapshot_id=snapshot.id,
                       outcome="rework", reason="Согласовать маркировку до запуска серии.", author=HEAD,
                       idea_version_before=idea.version, idea_version_after=idea.version,
                       result={"system_reason": None, "quorum": {"met": True, "counted": 3, "minimum": 3,
                               "head_present": True, "finance_present": True, "counts": {"rework": 3}},
                               "score": 62, "recommendation": "rework"}))
            db.flush()
            committee_meetings.save_protocol(db, actor, meeting)


def seed_content(db, products, photos):
    from apps.api.autopilot_models import AutopilotAction
    from apps.api.ai_job_models import AIJob
    from apps.api.mp_action_models import MPAction, MPAttribute, MPCategory
    from apps.api.marketing_models import MarketingCreator, MarketingExpenseLink, MarketingPlacement, MarketingPlacementItem, ShortLink, ShortLinkDay
    from apps.api.services import block_ai
    from apps.api.services.mp_actions import transition
    from apps.api.workspace_v2_models import WorkspaceSignalRule

    for provider, category in (("wb", "990001"), ("ozon", "990001:1"), ("ym", "990001")):
        db.add(row(MPCategory, provider=provider, external_id=category, name="Учебная категория · перекусы",
                   data={"source": "fixture"}, attributes_loaded=True))
        for key, title, kind in (("990011", "Состав", "text"), ("990012", "Масса нетто, г", "numeric")):
            db.add(row(MPAttribute, provider=provider, category_id=category, external_id=key,
                       name=title, required=True, data={"type": kind}, values_loaded=True))
    db.add(row(SKU, id="doc-candidate", code="TO-DEMO-900", name="Батончик · учебный выпуск",
               brand=BRAND, category="Батончики", price=279, cost=104, stock=0,
               ean="2000000000909", status="draft"))
    db.flush()
    candidate = (work / "products" / Path(photos["clean"]).name).read_bytes()
    db.add(row(DesignAsset, id="doc-candidate-export", sku_id="doc-candidate", name="Учебная обложка",
               kind="export", rights="Сгенерировано для учебной компании", data=candidate,
               width=480, height=480, sha256=sha256(candidate).hexdigest(), creator=HEAD))
    db.add(row(Audit, actor=HEAD, action="editor.exported",
               detail={"asset_id": "doc-candidate-export", "format": "ozon_square", "encoding": "png"}))
    db.add(row(DesignProject, id="doc-saved-image", sku_id="doc-candidate", preset_id="doc-brand",
               source_asset_id="doc-candidate-export", result_asset_id="doc-candidate-export",
               title="Учебная обложка",
               brief=f"AI карточка · запуск {uuid5(NAMESPACE_URL, 'doc-saved-image')}", settings={}))
    db.add(row(AutopilotPolicy, id="doc-reply-rule", provider="wb", kind="reply", mode="observe",
               observed_since=AT-timedelta(days=6), creator=HEAD,
               settings={"reply_triggers": [{"template_code": "doc_quality", "kind": "review", "min_rating": 4}]}))
    db.add(row(WorkspaceReplyTemplate, code="doc_quality", title="Благодарность за отзыв о вкусе",
               text="Спасибо за отзыв о нашей граноле! Передадим вашу оценку команде."))
    for index, (kind, title) in enumerate((("price", "Проверять нижнюю границу цены"),
                                          ("promo", "Учитывать маржу перед акцией"),
                                          ("ads_bid", "Следить за расходом на рекламу"))):
        policy = f"doc-rule-{index}"
        db.add(row(AutopilotPolicy, id=policy, provider="wb", kind=kind, mode="observe", observed_since=AT-timedelta(days=9),
                   settings={"min_margin_pct": "18", **({"ads_bid": {"strategy": "cpo", "max_bid": 300, "target_cpo": "20", "position_max": 5}} if kind == "ads_bid" else {})},
                   creator=HEAD, actor_roles=["head"]))
        db.add(row(AutopilotAction, policy_id=policy, policy_version=1, kind=kind, provider="wb", target_ref=f"doc-target-{index}",
                   sku_id="issues", account_id="wb", title=title, status=("observed", "preview", "rejected")[index],
                   reason="needs_review", source_hash="doc-fixture", source_snapshot={}, payload={},
                   request_key=policy, next_attempt_at=AT))
    for i, (status, before, after) in enumerate((("draft", "489.00", "519.00"), ("dry_run_ok", "569.00", "539.00"))):
        db.add(row(MPAction, id=f"doc-decision-{i}", provider="wb", kind="price", subject=f"doc-action-{i}",
                   payload={"autopilot": {"rule_id": "doc-rule-0"}, "sku_id": "issues"},
                   preview={"before": {"price": before}, "after": {"price": after}, "diff": []},
                   status=status, created_by=HEAD, finished_at=AT if i else None))
    deferred = row(MPAction, id="doc-decision-deferred", provider="wb", kind="price",
                   subject="Отложенная учебная проверка цены", payload={"sku_id": "clean"},
                   preview={"before": {"price": "379.00"}, "after": {"price": "395.00"}},
                   status="draft", created_by=HEAD, deferred_until=TODAY + timedelta(days=7), deferred_by=HEAD)
    db.add(deferred)
    db.flush()
    transition(db, deferred, "deferred", HEAD, deferred_until=deferred.deferred_until.isoformat(),
               defer_reason="Сверим новую себестоимость через неделю")
    db.add(row(MPAction, id="doc-decision-failed", provider="wb", kind="price", subject="doc-action-failed",
               payload={"sku_id": "issues"}, preview={"before": {"price": 519}, "after": {"price": 559}},
               status="failed", created_by=HEAD, finished_at=AT,
               error="Учебная ошибка: цена превысила согласованный предел"))
    db.add(row(MPAction, id="doc-card-checked", provider="wb", kind="card_update", subject="doc-card-checked",
               payload={"factory": {"sku_id": "issues", "source": "fixture"}, "sku_id": "issues"},
               preview={"before": {"title": "Арахис"}, "after": {"title": "Арахис печёный"}},
               status="dry_run_ok", created_by=HEAD, finished_at=AT))
    db.add(row(WorkspaceSignalRule, code="S2", mode="observe", config={"days": 14, "threshold": 10}))
    for index, (owner, name, read) in enumerate((
        (HEAD, "Себестоимость упаковки", []),
        ("local:doc-manager", "Обратная связь о вкусах", ["head", "designer"]),
        (HEAD, "План промо на четыре недели", ["marketplace_manager"]),
    )):
        table_id = f"doc-table-{index}"
        db.add(row(AITable, id=table_id, name=name, owner=owner, acl={"read": read}))
        db.flush()
        for position, (key, title, kind) in enumerate((
            ("sku", "Товар", "text"), ("value", "Стоимость, ₽", "money"), ("summary", "Вывод", "ai"),
            ("date", "Дата закупки", "date"),
        )):
            db.add(row(AITableColumn, id=f"{table_id}-column-{key}", table_id=table_id, key=key, title=title, type=kind, position=position,
                       config={"prompt": "Сформулируй вывод по полю sku"} if kind == "ai" else {}))
        db.add(row(AITableView, table_id=table_id, name="Рабочая сетка", kind="grid"))
        for position, product in enumerate(products[3:11]):
            db.add(row(AITableRow, id=f"{table_id}-row-{position}", table_id=table_id, position=position, created_by=owner, updated_by=owner,
                       cells={"sku": product.name, "value": int(product.cost)*100,
                              "date": str(TODAY-timedelta(days=position+1)),
                              "summary": "Расчёт проверен. Цена упаковки стабильна."}))
    db.flush()
    db.add(row(AICellRun, table_id="doc-table-0", row_id="doc-table-0-row-0",
               column_id="doc-table-0-column-summary", batch_id="doc-teaching-ai", requested_by=HEAD,
               status="done", output={"value": "Проверьте цену с новой упаковкой.", "confidence": 0.92},
               prompt_hash="doc-fixture", snapshot={}, finished_at=AT))
    db.add(row(AITableCellHistory, table_id="doc-table-0", row_id="doc-table-0-row-0",
               column_key="value", actor=HEAD, before={"value": 18400}, after={"value": 19200},
               row_version=2, created_at=AT-timedelta(hours=3)))
    query = {"source": "system", "metrics": ["revenue_operational", "units"], "dimensions": ["provider"],
             "period": {"relative": "last_30_days", "since": str(TODAY-timedelta(days=30)), "until": str(TODAY-timedelta(days=1))}}
    db.add(row(SavedReport, id="doc-sales-report", name="Продажи по площадкам", owner=HEAD, query=query))
    db.add(row(Dashboard, id="doc-dashboard", name="Перекусы в цифрах", owner=HEAD,
               widgets=[{"report_id": "doc-sales-report", "kind": "table", "title": "Продажи по площадкам", "x": 0, "y": 0, "width": 12, "height": 4}]))
    for i, (stage, name) in enumerate((
        ("draft", "Батончик с клюквой"), ("draft", "Гранола с чайной розой"),
        ("draft", "Печенье без сахара"), ("draft", "Ягодная пастила"),
        ("draft", "Гранола с лимоном"), ("approved", "Микс орехов и семечек"),
    )):
        db.add(row(Idea, id=f"doc-idea-{i}", title=name, concept="Перекус из цельного овса и фруктов",
                   price=360+i*30, cost=140+i*12, fees_pct=15, min_margin_pct=18,
                   components={}, status=stage, category="Снеки", audience="Покупатели офисных перекусов"))
    from apps.api.discovery_models import DevelopmentDossier
    from apps.api.sample_models import SupplierSample
    from apps.api.services.development import STAGES
    for index, (stage, label) in enumerate(STAGES):
        db.add(row(DevelopmentDossier, id=f"doc-dossier-{index}", title=f"{label} · овсяная линейка",
                   creator=HEAD, owner=HEAD, request_key=f"doc-dossier-{index}", supplier_id=f"doc-supplier-{index % 4}",
                   sku_id="clean", stage=stage, specification="Хрустящие хлопья, ягоды, пакет 300 г.",
                   due_on=str(TODAY+timedelta(days=index)), budget=84000+index*2500,
                   launched_on=str(TODAY-timedelta(days=8)) if stage == "launched" else None))
    for index, status in enumerate(("requested", "received", "accepted")):
        db.add(row(SupplierSample, supplier_id=f"doc-supplier-{index}", sku_id="clean", quantity=12,
                   assignee_id="doc-buyer", request_key=f"doc-sample-{index}", request_hash="fixture",
                   due_on=TODAY+timedelta(days=5-index), criteria=["Вес пачки 300 г", "Герметичная упаковка"],
                   note="Образец новой рецептуры", status=status))
    db.flush()
    seed_committee(db)
    db.add(row(BrandPreset, id="doc-brand", name=BRAND, background="#f5eee0", accent="#7d9267", text_color="#2e302a", font="Inter"))
    for index, product in enumerate(products[3:7]):
        photo = work / "products" / Path(photos[product.id]).name
        data = photo.read_bytes()
        asset = f"doc-asset-{index}"
        db.add(row(DesignAsset, id=asset, sku_id=product.id, name=product.name, kind="source",
                   rights="Сгенерировано для учебного стенда", data=data, width=480, height=480,
                   sha256=sha256(data).hexdigest(), creator=HEAD))
        db.add(row(DesignProject, id=f"doc-layout-{index}", sku_id=product.id, title=f"Обложка · {product.name}", brief="Подготовить фото для трёх площадок",
                   preset_id="doc-brand", source_asset_id=asset, result_asset_id=asset, settings={},
                   status="approved" if index == 1 else "draft"))
        db.add(row(ContentCard, sku_id=product.id, channel="WB", title=product.name,
                   description=f"Полезный перекус «{BRAND}» в индивидуальной упаковке.",
                   facts={"Состав": "Цельный овёс, ягоды", "Вес": "45 г"}, status="draft"))
    package_art = (work / "products" / Path(photos["clean"]).name).read_bytes()
    db.add(row(DesignAsset, id="doc-package", sku_id="clean", name="Этикетка · морская соль",
               kind="result", rights="Иллюстрация учебной компании", data=package_art,
               width=480, height=480, sha256=sha256(package_art).hexdigest(), creator="local:doc-designer"))
    db.add(row(DesignProject, id="doc-package-project", sku_id="clean", preset_id="doc-brand",
               source_asset_id="doc-package", result_asset_id="doc-package",
               title="Этикетка · морская соль",
               brief='AI упаковка · запуск учебной серии\nПараметры макета: {"deliverable":"mockup","width_mm":120,"height_mm":200}\nДой-пак, морская соль, 150 г',
               settings={"history": [{"version": 2, "action": "approve", "actor": HEAD,
                                      "at": AT.isoformat(), "comment": "Реквизиты и маркировка сверены"}]},
               status="approved", approved_by=HEAD, version=2))
    for i, (name, platform) in enumerate((("Городские завтраки", "telegram"), ("Овсяная полка", "vk"), ("Еда в дорогу", "youtube"))):
        db.add(row(MarketingCreator, id=f"doc-creator-{i}", name=name, platform=platform, audience=12400+i*4100))
        db.flush()
        db.add(row(MarketingPlacement, id=f"doc-placement-{i}", creator_id=f"doc-creator-{i}",
                   title=f"Дегустация · {name}", format="post", planned_on=TODAY+timedelta(days=i-2),
                   published_at=AT-timedelta(days=2) if i == 0 else None, status="published" if i == 0 else "planned",
                   planned_cost=8500+i*4250, reach=6100 if i == 0 else None, views=7800 if i == 0 else None, created_by=HEAD))
        db.flush()
        db.add(MarketingPlacementItem(placement_id=f"doc-placement-{i}", sku_id="doc-bundle", providers=["wb", "ozon"]))
    db.flush()
    db.add(MarketingExpenseLink(opex_entry_id="doc-ad-expense", placement_id="doc-placement-0",
                                amount_share=8500, matched_by="manual", created_by=HEAD))
    db.add(row(MarketingPlacement, id="doc-placement-imported", creator_id="doc-creator-0",
               title="Обзор овсяных снеков", format="post", planned_on=TODAY-timedelta(days=2),
               status="planned", planned_cost=8500, source_expense_id="doc-ad-expense", created_by=HEAD))
    link = row(ShortLink, id="doc-link", code="oatbox26", sku_id="issues", provider="wb",
               external_sku="1", placement_id="doc-placement-0", target_url="https://www.wildberries.ru/catalog/1/detail.aspx",
               label="Гранола в Telegram", auto=False, active=True, created_by=HEAD)
    db.add(link)
    db.flush()
    for index in range(1, 8):
        db.add(ShortLinkDay(link_id=link.id, day=TODAY-timedelta(days=index), clicks=32+index*4,
                            unique_visitors=26+index*3, bot_clicks=index, last_click_at=AT-timedelta(days=index)))
    actor = {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}
    context = block_ai.save(db, actor, block_ai.Context(
        block_id="doc-training-sales", title="Продажи батончиков", period="Последние 30 дней", values={"Продано, шт.": 342},
    ))
    db.add(row(AIJob, id="doc-job-explain", task_code="block_explain", subject_type="block", subject_id=context["id"],
               requested_by=HEAD, roles=["head"], idempotency_key="doc-job-explain", status="done",
               finished_at=now()-timedelta(minutes=8), result={"summary": "Продажи батончиков за 30 дней составили 342 штуки.",
               "drivers": [{"text": "Продано, шт.", "value": "342"}],
               "next_steps": ["Сверить наличие батончиков на складе."],
               "caveats": ["Два последних дня помечены как предварительные."]}))


def seed_site(db):
    berry_bar = db.scalar(select(SKU).where(SKU.tenant_id == TENANT, SKU.code == "TO-102"))
    product = db.get(SiteProduct, (TENANT, berry_bar.id))
    product.description = "Овсяный батончик с сушёной смородиной. Кислинка ягод дополняет вкус цельных хлопьев."
    db.add(row(FoodSpecification, sku_id=berry_bar.id, ingredients="Овсяные хлопья, смородина, яблочное пюре",
               energy_kcal=363, protein_g=7, fat_g=8, carbs_g=65, net_weight_g=45, shelf_life_days=180,
               source_note="Учебная этикетка партии ТО-102", facts_confirmed=True))
    db.add(row(SiteProfile, brand=BRAND,
               links={provider: f"https://quiet-oats.example/{provider}" for provider in PROVIDERS}, facts=[]))
    db.flush()
    reviews = site_api.Catalog(db, TENANT, ["reviews"]).reviews()
    if reviews:
        db.add(row(SiteHiddenReview, review_id=reviews[0][0], hidden=True))
    for index, (name, kind) in enumerate((("Витрина «Тихий овёс»", "browser"), ("Сервер каталога", "server"),
                                          ("Старая витрина", "browser"))):
        identity = f"doc-site-key-{index}"
        key = "stp_" + "DocTeachingCompany0".ljust(40, "0") if index == 0 else identity
        db.add(row(ApiClient, id=identity, key_prefix=key[:12], key_hash=sha256(key.encode()).hexdigest(),
                   name=name, kind=kind, scopes=["catalog", "prices"],
                   origins=["https://quiet-oats.example", os.environ["WEB_ORIGIN"]] if kind == "browser" else [],
                   rate_per_minute=90, revoked_at=AT-timedelta(days=5) if index == 2 else None,
                   revoked_by=HEAD if index == 2 else None, created_by=HEAD, last_used_at=AT-timedelta(hours=2+index)))
        db.flush()
        for age in range(1, 8):
            db.add(ApiClientUsage(client_id=identity, day=TODAY-timedelta(days=age),
                                  requests=103-age*7+index*32, errors=index, rejected=int(index == 2)))


def seed_shop(db):
    from apps.api.services import calc_settings, onec_stock, site_credentials
    from apps.api.shipment_models import ShipmentPlan
    from apps.api.site_models import ShopProduct
    from apps.api.workspace_models import ProductLink

    product = db.get(SKU, "clean")
    product.ean = "0123456789012"
    config = db.scalar(select(OnecStockSettings).where(OnecStockSettings.tenant_id == TENANT))
    config.excluded_warehouses = ["Резерв"]
    whole = db.scalar(select(WarehouseStockRow).where(
        WarehouseStockRow.snapshot_id == "doc-stock-0", WarehouseStockRow.code == product.code,
        WarehouseStockRow.warehouse == "Основной"))
    whole.code, whole.quantity = "BOX-TO-152", 60
    db.add(row(ProductLink, sku_id=product.id, system="onec", account="ff",
               external_id=whole.code, status="confirmed", unit_factor=2))
    db.add(row(WarehouseStockRow, snapshot_id="doc-stock-0", warehouse="Основной",
               code="TO-INCOMING", name="Пробная партия", quantity=14))
    snapshot = db.get(WarehouseStockSnapshot, "doc-stock-0")
    snapshot.row_count += 1
    db.flush()
    user = {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}
    onec_stock.reapply(db, user, snapshot)
    snapshot.total = sum(row["quantity"] for row in onec_stock.snapshot_items(db, TENANT, snapshot))
    after = snapshot.created_at + timedelta(seconds=1)
    db.add(row(ShipmentPlan, id="doc-shop-shipped", sku_id=product.id, sku_version=product.version, version=1,
               channel="WB", account_label="Учебный WB", origin_label="Основной", destination_label="Коледино",
               planned_on=TODAY, planned_units=30, sent_units=30, accepted_units=0, accepted_final=False,
               cancelled=False, source_ref="Учебная поставка", source_note="", head_hash="doc",
               created_at=after, updated_at=after))
    db.add(row(Receipt, id="doc-shop-quarantine", order_id="doc-order-1", received=7, remaining=7,
               defective=0, expires_on=TODAY+timedelta(days=60), lot="ТО-411", note="Учебная партия",
               quarantined=True, quarantine_reason="Проверка упаковки"))
    db.add(row(ShopProduct, sku_id="no-ads", excluded=True, updated_by=HEAD))
    calc_settings.update(db, user, 0, {"shop.reserve_pct": "10", "shop.include_paused": True})

    keys = {}
    for kind in ("feed", "server"):
        key = site_credentials.new_key(kind)
        keys[kind] = key
        db.add(row(ApiClient, name="Учебный магазин по API" if kind == "server" else "Учебная выгрузка магазина", kind=kind,
                   key_prefix=key[:12], key_hash=site_credentials.hash_key(key),
                   scopes=["nomenclature", "prices", "fulfillment"], origins=[], allowed_ips=["127.0.0.1"],
                   rate_per_minute=site_credentials.DEFAULT_RATES[kind], created_by=HEAD))
    with os.fdopen(os.open(work / "shop-keys.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as target:
        json.dump(keys, target)


def seed_reports(db):
    from apps.api.services.marketplace_analytics_worker import calculate_views, load_offers, replace
    from apps.api.services.marketplace_analytics_reconciliation import reconcile

    for provider in ("wb", "ozon"):
        account = db.get(MarketplaceAccount, provider)
        accounts = {account.id: account}
        offers = load_offers(db, TENANT, list(accounts))
        day = TODAY-timedelta(days=4)
        views, _ = calculate_views(db, TENANT, provider, accounts, offers, day)
        replace(db, TENANT, provider, day, AT, views)
        owner_rows = {view: [dict(item) for item in views[view][0]]
                      for view in ("drivers", "replenishment", "forecast", "abcxyz") if view in views}
        owner_blocks = {view: {key: [dict(item) for item in value]
                               for key, value in views[view][1].get("sections", {}).items() if isinstance(value, list)}
                        for view in ("dashboard", "scenarios") if view in views}
        if owner_rows.get("forecast"):
            first = owner_rows["forecast"][0]
            first["name"] = first.get("name", "Арахис") + " · файл поставщика"
        result = reconcile(provider, views, owner_rows, owner_blocks)
        replace(db, TENANT, provider, day, AT, {"reconciliation": ([], result)})


def run():
    (work / "products").mkdir()
    engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True)
    migrate(engine)
    if os.getenv("DOC_SCHEMA_CHECK") == "1":
        from alembic import command
        from alembic.config import Config
        with engine.begin() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            if ux4_profile:
                command.downgrade(config, "sh2a1b2c3d4e")
                command.upgrade(config, "head")
            if shop_profile:
                command.downgrade(config, "sa1a1b2c3d4e")
                command.upgrade(config, "head")
            command.check(config)
    with Session(engine) as db:
        seed_analytics(db, count=37, fix1=True, catalog_examples={
            identity: (code, name) for identity, (code, name, _) in CATALOG_EXAMPLES.items()
        })
        products, photos = seed_catalog(db)
        seed_trade(db, products)
        seed_streams(db)
        seed_people(db)
        seed_supply(db, products)
        seed_money(db)
        if ux4_profile:
            seed_source_review(db)
        if bank1_profile:
            seed_bank1(db)
        seed_content(db, products, photos)
        seed_site(db)
        seed_reports(db)
        if aig_profile:
            from apps.api.ai_job_models import AIJob
            from apps.api.ai_models import AIBudget, AIMonthLedger, AIRouteConfig
            from apps.api.services.anomalies import month_shift
            for code in ("block_explain", "anomaly_explain", "day_summary", "review_reply"):
                db.add(AIRouteConfig(tenant_id=TENANT, task_code=code, data_class="internal", provider="local_fixture",
                                     model="fixture", region="local", enabled=True, timeout_seconds=74, retries=2))
            db.add(row(AIBudget, scope="task", scope_key="block_explain", monthly_limit=12, monthly_limit_units=120000))
            db.add(row(AIMonthLedger, scope="task", scope_key="block_explain", month=now().strftime("%Y-%m"), spent_units=12345))
            db.add(row(AIJob, id="doc-admin-job-explain", task_code="block_explain", subject_type="block", subject_id="fixture",
                       requested_by="local:doc-admin", roles=["admin"], idempotency_key="doc-admin-job-explain",
                       status="done", finished_at=AT))
            for offset, amount in ((-3, 10_000), (-2, 10_000), (-1, 10_000), (0, 40_000)):
                month = month_shift((TODAY - timedelta(days=1)).replace(day=1), offset)
                db.add(row(OpexEntry, day=month, period=month, amount=amount, category="Аренда учебного склада",
                           category_code="aig_fixture_rent", created_by=HEAD))
        checked_at = now()
        for code, status, detail in (
            ("local_backup", "ok", "Последняя локальная копия проверена."),
            ("offsite_backup", "ok", "Внешняя копия проверена."),
            ("disk", "critical", "Занято 96 % диска."),
            ("onec", "ok", "Снимок обновлён сегодня."),
            ("marketplaces", "warning", "Поток заказов WB не обновился в срок."),
            ("nightly", "ok", "Ночная проверка завершилась без ошибок."),
            ("queue", "ok", "Нет просроченных задач в очереди."),
        ):
            db.add(row(SystemHealthCheck, code=code, status=status, detail=detail,
                       since=checked_at - timedelta(hours=2), checked_at=checked_at))
        if shop_profile:
            seed_shop(db)
        db.commit()
        for model in (SKU, MarketplaceOffer, MarketplaceFact, FactSKUDay, MarketplaceStockDay, ProductCostVersion,
                      Employee, Task, AITable, AITableRow, SiteProduct, PurchaseOrder, Receipt, WarehouseStockSnapshot):
            count = db.scalar(select(func.count()).select_from(model).where(model.tenant_id == TENANT))
            print(f"Учебные данные {model.__tablename__}: {count}", flush=True)
    from apps.api.services import insights_v3, platform_core
    with Session(engine) as db:
        user = platform_snapshots.current_actor(db, HEAD, TENANT)
        windows = [platform_core.period(f"{days}d", db, user) for days in (7, 30, 90)]
        sku_changes = insights_v3.parameters(db, user, sku_id="bulk-3")
        closed_changes = [insights_v3.parameters(db, user, relative=month_before(1).strftime("%Y-%m"), sku_id=sku_id)
                          for sku_id in (None, "bulk-3")]
        closed_changes.append(insights_v3.parameters(db, user, relative=month_before(2).strftime("%Y-%m")))
    platform_snapshots.enqueue(engine, user, "insights", sku_changes)
    for params in closed_changes:
        platform_snapshots.enqueue(engine, user, "insights", params)
    for window in windows:
        params = {"since": str(window.since), "until": str(window.until), "provider": "all"}
        if (window.until - window.since).days < 31:
            platform_snapshots.enqueue(engine, user, "sales_signals", params)
        platform_snapshots.enqueue(engine, user, "sales_prices", params)
        for provider in PROVIDERS:
            platform_snapshots.enqueue(engine, user, "sales_prices", {**params, "provider": provider})
    for days in (7, 30):
        for delay in (2, 3):
            end = TODAY - timedelta(days=delay)
            params = {"since": str(end-timedelta(days=days-1)), "until": str(end), "provider": "all"}
            platform_snapshots.enqueue(engine, user, "sales_signals", params)
            if days == 7:
                # The shared sales period can carry the completed week from Signals into Prices.
                platform_snapshots.enqueue(engine, user, "sales_prices", params)
    print("Учебные снимки:", platform_snapshots.tick(engine), flush=True)
    engine.dispose()
    (work / "seeded").touch()
    (work / "matrix.xlsx").write_bytes(write_book(
        [dict(code="TO-SUMMER", sku_id="doc-paused", status="Выведен", name="Гранола · летняя ягода")], [], [],
    ))
    (work / "matrix-guide.xlsx").write_bytes(write_book(
        [dict(code="TO-102", sku_id="bulk-1", status="Выведен", name="Батончики · смородина")], [], [],
    ))
    (work / "import.csv").write_text("Артикул;Название;Категория;Цена;Себестоимость\nTO-212;Гранола с грушей 300 г;Гранола;299;147\n", encoding="utf-8")
    (work / "import-template.csv").write_text("Артикул;Название;Категория;Цена;Себестоимость\nTO-215;Гранола с миндалём 300 г;Гранола;319;162\n", encoding="utf-8")
    (work / "warehouse.csv").write_text("Артикул;Название;Склад;Количество\nTO-152;Арахис с морской солью;Основной;255\nTO-152;Арахис с морской солью;Резерв;85\n", encoding="utf-8")
    (work / "parameters.json").write_text(json.dumps({
        "format": "slimteam.parameters.v1",
        "entries": [{"key": "supply.velocity_days", "scope": "", "value": 28}]
    }), encoding="utf-8")
    (work / "import-errors.csv").write_text("Артикул;Название;Категория;Цена;Себестоимость\nTO-213;Гранола с корицей;Гранола;299;0\nTO-214;Гранола с клюквой;Гранола;ошибка;105\n", encoding="utf-8")
    from openpyxl import Workbook
    costs = Workbook()
    costs.active.append(["SKU", "Себестоимость"])
    costs.active.append([CATALOG_EXAMPLES["issues"][0], 184.50])
    costs.active.append(["НЕИЗВЕСТНЫЙ", -10])
    costs.save(work / "costs.xlsx")
    statement = Workbook()
    sheet = statement.active
    sheet.title = "затраты факт"
    sheet.append(["Месяц", "Статья", "", "Контрагент", "Дата", "Выбытия",
                  "Т-банк поступления", "Т-банк кредиты", "Т-банк остаток"])
    for index, amount in enumerate((5800, "не указано")):
        day = TODAY - timedelta(days=index + 1)
        sheet.append([day.replace(day=1), "Услуги", "", "Форма пакета", day, amount,
                      None, None, 194700])
    statement.save(work / "statement.xlsx")
    app.state.public_site = PublicSiteState()
    app.include_router(public_site.router)
    app.add_exception_handler(SiteError, public_site.handle_error)
    app.middleware("http")(public_site.boundary)
    app.mount("/doc-products", StaticFiles(directory=work / "products"))
    stop = Event()

    def refresh_snapshots():
        snapshot_engine = create_engine(os.environ["DATABASE_URL"])
        try:
            while not stop.wait(5):
                platform_snapshots.tick(snapshot_engine)
        finally:
            snapshot_engine.dispose()

    ext1_worker = None
    if os.getenv("DOC_EXT1_SCENARIOS") == "1":
        from ext1_fixture import prepare
        ext1_worker = prepare(app, stop, with_push=os.getenv("DOC_PROFILE") == "ext1")
        ext1_worker.start()

    worker = Thread(target=refresh_snapshots, daemon=True)
    if err_profile:
        worker.start()
    try:
        uvicorn.run(app, host="127.0.0.1", port=api_port, access_log=False, timeout_graceful_shutdown=3)
    finally:
        stop.set()
        if ext1_worker is not None:
            ext1_worker.join(timeout=5)
        if err_profile:
            worker.join(timeout=5)


if __name__ == "__main__":
    run()
