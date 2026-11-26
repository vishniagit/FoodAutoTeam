"""FX fixture API, loopback only. All responses are generated in memory."""
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import parse_qs, urlsplit

DAY = date(2026, 11, 25)
PERIOD = {"since": "2026-11-19", "until": DAY.isoformat()}
PREVIOUS = {"since": "2026-11-12", "until": "2026-11-18"}
PROVIDERS = ("wb", "ozon", "ym")
TITLE = "Питательный белковый коктейль с карамелью, морской солью и ванилью"


def measure(value):
    return {"value": str(value), "complete": True, "reason": None}


def product(index):
    return {
        "id": f"sku-{index}", "code": str(12000000 + index), "name": f"{TITLE} · {index + 1}",
        "category": "Коктейли", "brand": "Фикстура", "status": "active", "photo_url": None,
        "marketplaces": list(PROVIDERS), "revenue": measure("1026449.47"), "units": measure(2700),
        "change": measure("6800.27"), "change_pct": measure("12.25"), "stock": measure(453),
        "sparkline": [{"day": day, "metrics": {"revenue": measure(value)}}
                      for day, value in ((PERIOD["since"], 35000), (PERIOD["until"], 41000))],
        "channels": [{"provider": provider, "share": measure(value), "revenue": measure(43000), "units": measure(450)}
                     for provider, value in zip(PROVIDERS, (52, 31, 17))],
        "lost_revenue": {"amount": measure("122500.37"), "units": measure(30), "days": 4},
    }


def trend(dimension, labels):
    return [
        {"dimensions": {dimension: value, "provider": provider},
         "metrics": {"revenue": measure(184020 + i * 4000 + j * 65000)},
         "previous_metrics": {"revenue": measure(161206 + i * 3700 + j * 54000)}}
        for i, value in enumerate(labels) for j, provider in enumerate(PROVIDERS)
    ]


def marketplace(provider, index):
    amounts = [184020, 155200, 142000, 200000, 160940, 178321, 73040]
    daily = [{"day": (date.fromisoformat(PERIOD["since"]) + timedelta(days=i)).isoformat(),
              "sales_quantity": 107, "returns_quantity": 4, "sales_amount": str(6100 + amount // (index + 1)),
              "return_amount": "6100", "net_amount": str(amount // (index + 1))}
             for i, amount in enumerate(amounts)]
    totals = {key: str(sum(int(row[key]) for row in daily)) for key in daily[0] if key != "day"}
    return {"provider": provider, "complete": True, "totals": totals, "daily": daily, "rows": [
        {"key": f"sku-{index}", "product_id": f"sku-{index}", "name": TITLE, "article": str(12000000 + index),
         "returns_share": "3.74", **totals},
    ]}


def promo(provider):
    return {
        "id": f"promo-{provider}", "provider": provider, "name": "Осенняя витрина",
        "start": PERIOD["since"], "end": PERIOD["until"], "items_count": 12,
        "items": [
            {"name": f"{TITLE} · {i + 1}", "external_sku": str(12000000 + i), "source_sku": f"sku-{i}",
             "joined": i % 2 == 0, "currency": "RUB", "action_price": "1399.12", "seller_price": "1495.99",
             "max_action_price": "1400.00", "plan_discount": "10", "profit": "199.50", "margin_pct": "14.26",
             "economics_source": {"kind": "marketplace", "label": "Фактические ставки площадки"},
             "reason": "Затраты на логистику рассчитаны по среднему за выбранный период"}
            for i in range(12)
        ],
    }


PLACEMENTS = [
    {"id": f"placement-{i}", "version": 1, "day": DAY.isoformat(), "title": "Выход в кулинарном канале к открытию сезона",
     "creator_name": "Кулинарная студия «Рецепты на каждый день»", "channel": "telegram", "format": "integration",
     "status": "published", "planned_cost": "1245999.90", "paid": "1208500.00", "clicks": 118307,
     "items": [{"sku_name": f"{TITLE} № {n}", "sku_id": f"sku-{n}"} for n in range(1 + i % 3)],
     "links": [{"active": True}], "needs_review": i % 2 == 0}
    for i in range(12)
]

ME = {
    "id": "local:fx-head", "tenant_id": "fx-fixtures", "name": "Руководитель", "roles": ["head"],
    "effective_roles": ["head"], "domain_roles": {}, "available_roles": {"head": "Руководитель"},
    "sections": ["products", "feedback", "sales"], "permissions": [
        "catalog.read", "catalog.write", "audit.read", "sales.read", "reviews.read",
        "finance.read", "marketing.read", "marketing.write", "marketplace_reports.read",
    ],
    "prefs": {"sales": {"period": "30d", "provider": "all", "compare": "previous_period"}},
}

CHART = {"view": "line", "metric": "", "period": "loaded", "compare": "previous",
         "compare_by": "series", "grain": "day", "hidden": [], "breakdown": "original",
         "mode": "absolute", "zero": True, "top": 5}

RESPONSES = {
    "/health": {"ok": True},
    "/v3/me": ME,
    "/v3/jobs": {"active": 0, "items": []},
    "/v3/health": {"marketplaces": [], "stale_sources": []},
    "/v3/views": {"items": []},
    "/v3/custom-fields": {"items": [], "can_configure": False},
    "/v3/products/catalog/status-reasons": {"reasons": [{"id": "season", "label": "Сезонная пауза"}]},
    "/v3/products/catalog/switch-off-candidates": {"idle": [], "resume_due": []},
    "/v3/products/matrix": {"items": [
        {"id": f"sku-{i}", "code": str(12000000 + i), "name": f"Коктейль с ванилью · {i + 1}",
         "kind": "bundle", "status": "active", "aliases": [], "cards": [], "components": [], "issues": []}
        for i in range(4)
    ], "total": 4, "has_more": False},
    "/v3/feedback": {"items": [], "next_cursor": None},
    "/v3/feedback/templates": [],
    "/v3/feedback/insights": {
        "days": 90, "top_themes": [{"title": "Упаковка", "count": 152, "delta": 6}],
        "providers": [{"provider": p, "count": 152, "average": "4.5", "unanswered": 17,
                       "unanswered_share": str(28 + i * 10),
                       "rating_trend": [{"day": d, "average": str(4.1 + i * .25)}
                                        for d in (PERIOD["since"], PERIOD["until"])]} for i, p in enumerate(PROVIDERS)],
        "products": [
            {"sku_id": f"sku-{i}", "name": f"{TITLE} · {i + 1}", "count": 64 - i,
             "themes": {"product_quality": 6, "damaged_packaging": 3, "late_delivery": 2,
                        "Посторонний запах": 1, "Товар отличается от описания": 3}}
            for i in range(64)
        ], "reason": None,
    },
    "/v3/sales/trends": {"period": PERIOD, "previous_period": PREVIOUS,
                        "weekly": trend("week", ("2026-11-09", "2026-11-16", "2026-11-23")),
                        "monthly": trend("month", ("2026-09-01", "2026-10-01", "2026-11-01")),
                        "categories": trend("category", ("Закуски", "Белковые коктейли", "Напитки")),
                        "growing": [], "falling": []},
    "/v3/sales/seasonality": {"items": [{"month": "2026-11", "index": "1.1"}]},
    "/v3/sales/marketplaces": {"period": PERIOD, "calculated_at": f"{DAY}T12:00:00Z",
                              "sources": [marketplace(p, i) for i, p in enumerate(PROVIDERS)]},
    "/v3/marketing/creators": [],
    "/v3/marketing/placements": PLACEMENTS,
}


class FixtureAPI(BaseHTTPRequestHandler):
    def respond(self, value, status=200, headers=()):
        payload = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        query = parse_qs(url.query)
        if path == "/v3/products":
            limit = min(int(query.get("limit", ["60"])[0]), 60)
            self.respond({"items": [product(i) for i in range(limit)], "total": limit,
                          "categories": ["Коктейли"], "period": PERIOD, "next_cursor": None})
        elif path == "/v3/sales/promos":
            selected = query.get("identity")
            self.respond({"financial": True, "items": [promo(p) for p in ("ozon", "wb")
                                                      if not selected or selected == [f"promo-{p}"]]})
        elif path.startswith("/v3/charts/preferences/"):
            chart = path.rsplit("/", 1)[-1]
            view = "table" if chart.startswith("sales.trends.") else "bar" if chart == "sales.marketplaces.daily" else "line"
            self.respond({**CHART, "view": view})
        elif path in RESPONSES:
            self.respond(RESPONSES[path])
        else:
            self.respond({"detail": "Нет фикстуры для пути"}, status=404)

    def do_POST(self):
        if self.path == "/auth/local/login":
            self.respond({"ok": True}, headers=[("Set-Cookie", "fx=local-head; Path=/; HttpOnly; SameSite=Strict")])
        elif self.path == "/v3/explain":
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.respond({"label": "Показатель", "unit": "", "value": None, "period": request["period"],
                          "formula": [], "gaps": [{"text": "Нет детализации для синтетических данных стенда"}]})
        else:
            self.respond({"detail": "Стенд только для чтения"}, status=405)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 13289), FixtureAPI).serve_forever()
