"""Disposable teaching company, served by the actual platform API."""
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
from random import Random
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
work = Path(os.environ["TMPDIR"]).resolve()
if work.parent != Path("/tmp") or not work.name.startswith("codex-DOCS-browser-"):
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
    OZON_PERFORMANCE_CLIENT_ID="fixture",
    OZON_PERFORMANCE_CLIENT_SECRET="fixture",
    YANDEX_API_TOKEN="fixture",
    YANDEX_BUSINESS_ID="1",
    WEB_ORIGIN="http://127.0.0.1:13296",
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

from apps.api.ai_table_models import AICellRun, AITable, AITableColumn, AITableRow, AITableView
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
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceJob, MarketplaceOffer, MarketplaceStream
from apps.api.models import SKU, Audit, Notification, Task, TaskApproval, now
from apps.api.opex_models import CashAccount, CashMonthlyPlan, OpexEntry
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
from apps.api.warehouse_stock_models import OnecStockSettings, WarehouseStockRow, WarehouseStockSnapshot
from apps.api.workspace_models import BrandPreset, BundleComponent, ContentCard, DesignAsset, DesignProject, Employee, Idea, ImportBatch, PurchaseOrder, QualityDocument, Receipt, Supplier
from apps.api.workspace_v2_models import WorkspaceProcess, WorkspaceProductDetail, WorkspaceReplyTemplate
from tests.ms8_fixture import TENANT, seed as seed_analytics

HEAD = "local:doc-head"
PASSWORD = "doc-local-fixture-only"
BRAND = "Тихий овёс"
PROVIDERS = {"wb": "WB", "ozon": "Ozon", "ym": "Яндекс Маркет"}
STAFF = (
    ("head", "head", "Марина Соколова"),
    ("manager", "marketplace_manager", "Денис Крылов"),
    ("designer", "designer", "Алина Ветрова"),
    ("buyer", "buyer", "Илья Рощин"),
    ("finance", "finance", "Вера Белова"),
    ("logistics", "logistician", "Кирилл Морозов"),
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
        product.channels = list(PROVIDERS.values()) if product.status == "active" else [PROVIDERS["wb"]]
        if existing:
            existing.name = product.name
            existing.article = product.code
        for p, label in PROVIDERS.items():
            if existing and existing.account_id == p:
                continue
            if p != "wb" and product.status != "active":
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
    db.flush()
    return products, photos


def add_fact(db, provider, kind, key, external, day, category, **fields):
    db.add(row(MarketplaceFact, account_id=provider, kind=kind, source_id=key, day=day, external_sku=external,
               category=category, payload_hash="doc-seed", job_id=f"{provider}-{kind}",
               raw=fields.pop("raw", {}), **fields))


def seed_trade(db, products):
    rng = Random(28112026)
    offers = list(db.scalars(select(MarketplaceOffer).where(MarketplaceOffer.sku_id.is_not(None))
                             .order_by(MarketplaceOffer.account_id, MarketplaceOffer.sku_id)))
    by_id = {product.id: product for product in products}
    finance_totals = {}
    stocks = {(stock.account_id, stock.offer_key, stock.day) for stock in db.scalars(select(MarketplaceStockDay))}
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
        price, cost = int(product.price), int(product.cost)
        for offset in range(150, 0, -1):
            day = TODAY - timedelta(days=offset)
            out = product.id in ("issues", "no-ads", "bulk-13") and offset < 8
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
            ads = units * 11 if (number + offset // 7) % 3 == 0 else 0
            mask = sum(BITS.values()) if offset >= 3 else sum(BITS[key] for key in ("orders", "orders_units", "units", "revenue_operational"))
            row_metrics = dict(orders=orders, orders_units=orders, units=units, returns=returns, returns_amount=returns*price,
                               revenue=revenue, revenue_operational=revenue, commission=revenue*13//100,
                               logistics=units*35, storage=4, acquiring=revenue//50, ads=ads, other_mp_costs=0,
                               cogs=(units-returns)*cost, profit_known=revenue*85//100 - units*35 - ads - (units-returns)*cost)
            db.add(row(FactSKUDay, account_id=p, provider=p, day=day, sku_id=product.id, offer=external,
                       grain="offer", complete_mask=mask, seller_units=units, seller_amount=revenue,
                       buyer_amount=revenue, **row_metrics))
            finance_totals[p, day] = finance_totals.get((p, day), 0) + revenue
            if number % 4 == 0 or offset <= 14:
                key = f"doc-{external}-{day}"
                warehouse = ("Коледино", "Казань", "Екатеринбург", "Ростов-на-Дону")[(offset+number) % 4]
                add_fact(db, p, "orders", key, external, day, "ordered", quantity=orders, warehouse=warehouse,
                         raw={"regionName": warehouse, "cluster_to": warehouse})
                if units:
                    add_fact(db, p, "sales", key, external, day, "sale", quantity=units, warehouse=warehouse, amount=price*units,
                             raw={"priceWithDisc": price, "finishedPrice": price-20, "forPay": price*units*85//100, "regionName": warehouse})
                if returns:
                    add_fact(db, p, "sales", key+"-return", external, day, "return", quantity=returns, amount=returns*price)
                if offset <= 14 and (number % 3 == 0 or product.id == "no-ads") and (p, external, day) not in stocks:
                    db.add(row(MarketplaceStockDay, account_id=p, provider=p, sku_id=product.id, offer_key=external,
                               day=day, stock_end=0 if out else product.stock, in_stock=not out and product.stock > 0))
        add_fact(db, p, "stocks", f"doc-stock-{external}", external, TODAY-timedelta(days=1), "quantity",
                 quantity=0 if product.id in ("issues", "bulk-13", "no-ads") else product.stock, warehouse="Коледино")
        for offset in (1, 7, 14, 21, 28):
            day = TODAY-timedelta(days=offset)
            add_fact(db, p, "prices", f"doc-{external}-{day}", external, day, "prices", amount=price-offset%3*15,
                     raw={"sizes": [{"price": price}], "discount": 5 + offset % 9})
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
            for offset in (1, 4, 8, 15, 22):
                add_fact(db, p, "ads", f"doc-{external}-{offset}", external, TODAY-timedelta(days=offset), "42",
                         quantity=14, amount=345, raw={"advertId": 42, "campaign_name": "Гранола — поиск",
                                                       "views": 7600, "clicks": 340, "orders": 14, "sum_price": 3420})
    for (provider, day), revenue in finance_totals.items():
        db.add(row(FactSKUDay, account_id=provider, provider=provider, day=day, offer="", grain="provider",
                   complete_mask=sum(BITS.values()) if (TODAY-day).days >= 3 else
                   sum(BITS[key] for key in ("orders", "orders_units", "units", "revenue_operational"))))
        if (TODAY-day).days >= 3:
            add_fact(db, provider, "finance", f"doc-fin-{day}", "", day, "sale", amount=revenue,
                     raw={"docTypeName": "Продажа", "sellerOperName": "Продажа", "quantity": 1,
                          "retailPriceWithDisc": revenue, "forPay": revenue*85//100,
                          "total_amount": {"amount": revenue*85//100},
                          "posting": {"products": [{"sku": 4, "quantity": 1,
                          "commission": {"sale_amount": {"amount": revenue}, "sale_commission": {"amount": -(revenue*15//100)}}}]}})
    for p in PROVIDERS:
        for kind in ("orders", "finance", "stocks"):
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
    add_fact(db, "wb", "reviews", "doc-unanswered-review", "1", TODAY-timedelta(days=1), "review",
             quantity=3, raw={"text": "После перевозки шов пачки разошёлся.", "state": "none"})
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

    db.add(row(CompanyTaskType, code="doc_warehousing", name="Сверка поставки", role="logistician",
               priority="high", due_days=2, checklist=["Сверить накладную", "Проверить упаковку"],
               created_by=HEAD))
    db.add(row(Automation, id="doc-automation", name="Срочная задача руководителю", trigger="task.created",
               conditions=[{"field": "priority", "op": "eq", "value": "high"}],
               actions=[{"type": "notify", "roles": ["head"], "text": "Срочная задача: {title}"}],
               run_count=3, last_run_at=AT-timedelta(hours=1), created_by=HEAD))
    db.add(row(AutomationRun, automation_id="doc-automation", event_key="task:doc-task-0", status="done",
               detail={"notified": ["head"]}))
    digest = hash_password(PASSWORD)
    sections = ("shell", "home", "tasks", "products", "sales", "finance", "supply", "new-products",
                "team", "tables", "reports", "factory", "editor", "feedback", "autopilot", "settings", "insights")
    for slug, role, name in STAFF:
        identity = "doc-" + slug
        subject = "local:" + identity
        db.add(row(Employee, id=identity, subject=subject, name=name, roles=[role]))
        if slug in ("head", "manager", "designer"):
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
    processes_v2.launch(db, {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}, "doc-process",
                        processes_v2.RunInput(version=1, title="Гранола с черникой", start_on=TODAY))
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
                       "Фото пастилы готовы к проверке.",
                   )[index-1], request_key=f"doc-chat-{index}", request_hash=f"doc-chat-{index}"))
    db.add(row(Audit, actor=HEAD, action="catalog.view", detail={"sku_id": "doc-bundle", "note": "Учебная проверка матрицы"}))


def seed_supply(db, products):
    for index, name in enumerate(("Северные зёрна", "Ягодный берег", "Форма пакета", "Сухой фрукт")):
        db.add(row(Supplier, id=f"doc-supplier-{index}", name=name, country="Россия",
                   language="Русский", status="active", lead_days=5+index*3, moq=24*(index+1), pack_size=12))
    for index, state in enumerate(("draft", "approved", "sent", "received")):
        db.add(row(PurchaseOrder, id=f"doc-order-{index}", supplier_id=f"doc-supplier-{index}",
                   sku_id=("issues", "clean", "bulk-1", "bulk-3")[index], quantity=120+index*60,
                   unit_cost=93+index*14, expected_on=TODAY+timedelta(days=8-index*3),
                   status=state, note="Фасовка по 12 штук", approved_by=HEAD if index else None))
    for index in (0, 1):
        db.add(row(Receipt, id=f"doc-receipt-{index}", order_id="doc-order-3", received=120, remaining=104 if index else 53, defective=4 if index else 0,
                   expires_on=TODAY+timedelta(days=24+index*65), lot=f"ТО-{301+index}",
                   note="Упаковка проверена" if not index else "Образец на проверке",
                   quarantined=bool(index), quarantine_reason="Расхождение веса" if index else ""))
    for offset in (9, 2, 0):
        snapshot = f"doc-stock-{offset}"
        db.add(row(WarehouseStockSnapshot, id=snapshot, as_of=TODAY-timedelta(days=offset), source="api",
                   payload_hash=snapshot, row_count=len(products), total=sum(p.stock for p in products), author=HEAD))
        for i, product in enumerate(products):
            db.add(row(WarehouseStockRow, snapshot_id=snapshot, warehouse=("Основной", "Резерв")[i % 2],
                       code=product.code, name=product.name, quantity=product.stock))
    db.add(row(OnecStockSettings, last_received_at=AT-timedelta(hours=4), warning_hours=24, task_hours=48))


    from apps.api.cost_models import LotCost
    from apps.api.shipment_models import ShipmentPlan
    from apps.api.supplier_sku_models import SupplierSKUCondition
    from apps.api.workspace_models import InventoryIssue
    for index, identity in enumerate(("issues", "clean", "bulk-1", "bulk-3")):
        db.add(row(SupplierSKUCondition, id=f"doc-condition-{index}", sku_id=identity, supplier_id=f"doc-supplier-{index}",
                   version=1, supplier_version=1, sku_version=1, assignment="primary", state="active",
                   lead_days=7+index, moq=48, pack_units=12, conditions="Доставка на склад ФФ, аванс 30 %",
                   source_ref=f"Договор №{101+index}", effective_on=TODAY-timedelta(days=35), head_hash="fixture",
                   created_at=AT, updated_at=AT))
    db.add(row(InventoryIssue, reference="ТО-ВЫД-118", sku_id="bulk-3", quantity=12,
               purpose="Дегустация и проверка упаковки", actor=HEAD,
               allocations=[{"receipt_id": "doc-receipt-0", "lot": "ТО-301",
                             "expires_on": str(TODAY+timedelta(days=24)), "quantity": 12}]))
    db.add(row(LotCost, receipt_id="doc-receipt-0", effective_on=TODAY-timedelta(days=4),
               base_cost_source="Счёт Северные зёрна", charges=[], basis={}, calculation={},
               unit_cost=110, total_cost=13200, creator=HEAD))
    db.add(row(ShipmentPlan, id="doc-shipment", sku_id="clean", sku_version=1, version=1, channel="WB",
               account_label=BRAND, origin_label="Склад ФФ · Основной", destination_label="Коледино",
               planned_on=TODAY+timedelta(days=5), planned_units=240, sent_units=0, accepted_units=0,
               accepted_final=False, cancelled=False, source_ref="План №41", source_note="Четыре короба",
               head_hash="fixture", created_at=AT, updated_at=AT))

def month_before(offset):
    month = TODAY.replace(day=1)
    for _ in range(offset):
        month = (month-timedelta(days=1)).replace(day=1)
    return month


def seed_money(db):
    from apps.api.services import payout_register_v2, payouts_v2
    from apps.api.unit_sync_models import FFNorm

    actor = {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}
    periods = [item for item in payouts_v2.overview(db, actor)["items"]
               if item["closed"] and Decimal(item["amount"]) > 3000]
    for i, item in enumerate(periods[:2]):
        amount = Decimal(item["amount"]) - (Decimal("1475.50") if i else Decimal(0))
        payout_register_v2.receive(db, actor, item["provider"], item["since"], payout_register_v2.Received(
            amount=amount, received_on=min(date.fromisoformat(item["until"])+timedelta(days=1), TODAY),
            bank_account="Расчётный счёт «Тихий овёс»", document=f"Учебная выписка №{36+i}",
            note="Суммы сверены по реестру" if not i else "Удержание в выписке выше ожидаемого",
            idempotency_key=str(uuid5(NAMESPACE_URL, f"doc-payout-{i}")),
        ))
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
            ("Реклама", "ads", "Городские завтраки", 42000), ("Сырьё", "supplier", "Северные зёрна", 119000),
        )):
            db.add(row(OpexEntry, day=min(month+timedelta(days=index*3), TODAY), period=month,
                       category=category, category_code=code, counterparty=counterparty, amount=amount+offset*2150,
                       account="main", kind="supplier_payment" if index == 3 else "opex",
                       note="Плановая закупка" if index == 3 else "По счёту поставщика",
                       created_by=HEAD, source_key=f"doc-money-{offset}-{index}"))
            db.add(row(CashMonthlyPlan, period=month, amount=amount+5000, category_code=code, category=category,
                       kind="opex", source_key=f"doc-plan-{offset}-{index}", source={"type": "manual"}, issues=[]))
    db.add(row(OpexEntry, day=TODAY-timedelta(days=2), period=month_before(0), category="Реклама",
               category_code="ads", kind="opex", amount=8500, counterparty="Городские завтраки",
               account="main", note="Размещение Telegram", created_by=HEAD))
    from apps.api.expense_models import ExpenseRequest
    from apps.api.order_payment_models import OrderPaymentPlan, OrderPaymentStage
    month = month_before(0)
    for i, title in enumerate(("Поддержка витрины", "Тара для снека", "Проверка пищевой ценности")):
        amount = 14000 + i*7200
        db.add(row(ExpenseRequest, title=title, counterparty="Форма пакета", amount=amount, pnl_code="opex",
                   allocations=[{"month": str(month)[:7], "amount": str(amount)}], payment_schedule=[],
                   source_note="Счёт поставщика", documents=[], created_by=HEAD))
    db.add(row(OrderPaymentPlan, id="doc-payment", order_id="doc-order-1", order_version=1,
               order_hash="fixture", head_hash="fixture", version=1, status="draft", total_units=1926000,
               source_ref="Счёт П-114", source_note="Предоплата за ягоды", created_at=AT, updated_at=AT))
    db.add(row(OrderPaymentStage, id="doc-payment-advance", plan_id="doc-payment", stage_id="advance", label="Аванс 30 %",
               due_on=TODAY+timedelta(days=3), amount_units=577800))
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
            if offset or code in ("sales", "returns", "cogs", "company_opex", "advertising"):
                db.add(row(PnlManualLine, month_id=book.id, code=code, mode="replace",
                           amount=amounts.get(code, 0), source_note="Сводка за месяц · учебный учёт",
                           verified=bool(offset) or code != "cogs", source_proof=item["auto"].get("basis_hash"),
                           created_by=HEAD))
            if code in amounts:
                db.add(row(PnlBudgetLine, month_id=book.id, code=code, amount=amounts[code]*11//10, created_by=HEAD))
        if offset in (1, 2, 3):
            db.flush()
            report = pnl.snapshot(pnl.report(db, actor, key))
            report["status"] = "closed"
            book.status = "closed"
            book.closed_snapshot = report
            db.add(row(PnlRevision, month_id=book.id, version=1, action="close", reason="Учебная сверка завершена",
                       snapshot=report, fingerprint=pnl.digest(report), created_by=HEAD))


def seed_content(db, products, photos):
    from apps.api.autopilot_models import AutopilotAction
    from apps.api.ai_job_models import AIJob
    from apps.api.mp_action_models import MPAction, MPAttribute, MPCategory
    from apps.api.marketing_models import MarketingCreator, MarketingPlacement, MarketingPlacementItem, ShortLink, ShortLinkDay
    from apps.api.services import block_ai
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
        )):
            db.add(row(AITableColumn, id=f"{table_id}-column-{key}", table_id=table_id, key=key, title=title, type=kind, position=position,
                       config={"prompt": "Сформулируй вывод по полю sku"} if kind == "ai" else {}))
        db.add(row(AITableView, table_id=table_id, name="Рабочая сетка", kind="grid"))
        for position, product in enumerate(products[3:11]):
            db.add(row(AITableRow, id=f"{table_id}-row-{position}", table_id=table_id, position=position, created_by=owner, updated_by=owner,
                       cells={"sku": product.name, "value": int(product.cost)*100, "summary": "Расчёт проверен. Цена упаковки стабильна."}))
    db.flush()
    db.add(row(AICellRun, table_id="doc-table-0", row_id="doc-table-0-row-0",
               column_id="doc-table-0-column-summary", batch_id="doc-teaching-ai", requested_by=HEAD,
               status="done", output={"value": "Проверьте цену с новой упаковкой.", "confidence": 0.92},
               prompt_hash="doc-fixture", snapshot={}, finished_at=AT))
    query = {"source": "system", "metrics": ["revenue_operational", "units"], "dimensions": ["provider"],
             "period": {"relative": "last_30_days", "since": str(TODAY-timedelta(days=30)), "until": str(TODAY-timedelta(days=1))}}
    db.add(row(SavedReport, id="doc-sales-report", name="Продажи по площадкам", owner=HEAD, query=query))
    db.add(row(Dashboard, id="doc-dashboard", name="Перекусы в цифрах", owner=HEAD,
               widgets=[{"report_id": "doc-sales-report", "kind": "table", "title": "Продажи по площадкам", "x": 0, "y": 0, "width": 12, "height": 4}]))
    for i, (stage, name) in enumerate((
        ("idea", "Батончик с клюквой"), ("research", "Гранола с чайной розой"),
        ("packaging", "Печенье без сахара"), ("samples", "Ягодная пастила"),
        ("launch", "Гранола с лимоном"), ("approved", "Микс орехов и семечек"),
    )):
        db.add(row(Idea, id=f"doc-idea-{i}", title=name, concept="Перекус из цельного овса и фруктов",
                   price=360+i*30, cost=140+i*12, fees_pct=15, min_margin_pct=18,
                   components={}, status=stage, category="Снеки", audience="Покупатели офисных перекусов"))
    from apps.api.committee_models import CommitteeCase, CommitteeMeeting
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
    db.add(row(CommitteeCase, id="doc-committee", idea_id="doc-idea-0", idea_version=1, state="draft", owner_id=HEAD,
               due_at=AT+timedelta(days=4)))
    db.add(row(CommitteeMeeting, starts_at=AT+timedelta(days=4), ends_at=AT+timedelta(days=4, hours=1),
               timezone="Europe/Moscow", extraordinary=False, chair_subject=HEAD, secretary_subject="local:doc-manager"))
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
               finished_at=AT-timedelta(minutes=25), result={"summary": "Рост по трём площадкам обеспечили вкусы с ягодами.",
               "drivers": [], "next_steps": ["Сверить остаток пастилы."], "caveats": []}))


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
                   origins=["https://quiet-oats.example", "http://127.0.0.1:13296"] if kind == "browser" else [],
                   rate_per_minute=90, revoked_at=AT-timedelta(days=5) if index == 2 else None,
                   revoked_by=HEAD if index == 2 else None, created_by=HEAD, last_used_at=AT-timedelta(hours=2+index)))
        db.flush()
        for age in range(1, 8):
            db.add(ApiClientUsage(client_id=identity, day=TODAY-timedelta(days=age),
                                  requests=103-age*7+index*32, errors=index, rejected=int(index == 2)))


def seed_reports(db):
    from apps.api.services.marketplace_analytics_worker import calculate_views, load_offers, replace

    for provider in ("wb", "ozon"):
        account = db.get(MarketplaceAccount, provider)
        accounts = {account.id: account}
        offers = load_offers(db, TENANT, list(accounts))
        day = TODAY-timedelta(days=4)
        views, _ = calculate_views(db, TENANT, provider, accounts, offers, day)
        replace(db, TENANT, provider, day, AT, views)


def run():
    (work / "products").mkdir()
    engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True)
    migrate(engine)
    if os.getenv("DOC_SCHEMA_CHECK") == "1":
        from alembic import command
        from alembic.config import Config
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.check(config)
    with Session(engine) as db:
        seed_analytics(db, count=37, fix1=True)
        products, photos = seed_catalog(db)
        seed_trade(db, products)
        seed_streams(db)
        seed_people(db)
        seed_supply(db, products)
        seed_money(db)
        seed_content(db, products, photos)
        seed_site(db)
        seed_reports(db)
        db.commit()
        for model in (SKU, MarketplaceOffer, MarketplaceFact, FactSKUDay, MarketplaceStockDay, ProductCostVersion,
                      Employee, Task, AITable, AITableRow, SiteProduct, PurchaseOrder, Receipt, WarehouseStockSnapshot):
            count = db.scalar(select(func.count()).select_from(model).where(model.tenant_id == TENANT))
            print(f"Учебные данные {model.__tablename__}: {count}", flush=True)
    user = {"id": HEAD, "tenant_id": TENANT, "roles": ["head"]}
    for bucket in (7, 30):
        for delay in (2, 3):
            end = TODAY-timedelta(days=delay)
            params = {"since": str(end-timedelta(days=bucket-1)), "until": str(end), "provider": "all"}
            for kind in ("sales_signals", "sales_prices"):
                platform_snapshots.enqueue(engine, user, kind, params)
            platform_snapshots.enqueue(engine, user, "sales_prices", {**params, "provider": "wb"})
    print("Учебные снимки:", platform_snapshots.tick(engine), flush=True)
    engine.dispose()
    (work / "seeded").touch()
    (work / "matrix.xlsx").write_bytes(write_book(
        [dict(code="ISSUES", sku_id="issues", status="Выведен", name="Арахис с замечаниями")], [], [],
    ))
    (work / "import.csv").write_text("Артикул;Название;Категория;Цена;Себестоимость\nTO-212;Гранола с грушей 300 г;Гранола;299;147\n", encoding="utf-8")
    (work / "import-errors.csv").write_text("Артикул;Название;Категория;Цена;Себестоимость\nTO-213;Гранола с корицей;Гранола;299;0\nTO-214;Гранола с клюквой;Гранола;ошибка;105\n", encoding="utf-8")
    from openpyxl import Workbook
    costs = Workbook()
    costs.active.append(["SKU", "Себестоимость"])
    costs.active.append(["ISSUES", 184.50])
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
    uvicorn.run(app, host="127.0.0.1", port=13297, access_log=False, timeout_graceful_shutdown=3)


if __name__ == "__main__":
    run()
