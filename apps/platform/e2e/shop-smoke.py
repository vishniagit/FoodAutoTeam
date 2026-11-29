"""Exercise the public routes with curl on the disposable Shop teaching stand."""
import csv
import io
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlencode
from xml.etree import ElementTree

origin = "http://127.0.0.1:13299"
work = Path(os.environ["TMPDIR"])
if work.parent != Path("/tmp") or not work.name.startswith(os.environ["DOC_WORK_PREFIX"] + "-"):
    raise SystemExit("Запустите DOC_PROFILE=shop apps/platform/e2e/doc-run.sh check")
keys = json.loads((work / "shop-keys.json").read_text())


def get(path, *, feed=False):
    url = origin + "/public/v1/" + path
    if feed:
        url += "?" + urlencode({"key": keys["feed"]})
    config = f'url = "{url}"\n'
    if not feed:
        config += f'header = "X-Api-Key: {keys["server"]}"\n'
    output = subprocess.run(
        ["curl", "--disable", "--noproxy", "*", "--fail", "--silent", "--max-time", "10", "--config", "-"],
        input=config.encode(), capture_output=True, check=True,
    )
    return output.stdout


catalog = json.loads(get("nomenclature?limit=2"))
item = json.loads(get("nomenclature/TO-152"))["data"]
stock = json.loads(get("stock/fulfillment?codes=TO-152,TO-SUMMER&detail=warehouses"))
assert catalog["meta"]["count"] == 2 and catalog["meta"]["next_cursor"]
assert item["code"] == "TO-152" and item["price"] > 0
assert stock["data"][0]["on_hand"] == 120 and stock["data"][0]["quantity"] == 71
assert stock["data"][0]["warehouses"] == [{"name": "Основной", "quantity": 120}]
assert stock["data"][1]["quantity"] == 0
print("/nomenclature", json.dumps({"count": catalog["meta"]["count"], "has_next": bool(catalog["meta"]["next_cursor"])}))
print("/nomenclature/TO-152", json.dumps({key: item[key] for key in ("code", "barcode", "price")}, ensure_ascii=False))
print("/stock/fulfillment", json.dumps({
    "articles_unmatched": stock["meta"]["snapshot"]["articles_unmatched"],
    "data": [{key: row[key] for key in ("code", "on_hand", "quantity", "deductions")} for row in stock["data"]],
}, ensure_ascii=False))
xml = ElementTree.fromstring(get("feeds/catalog.yml", feed=True))
offer = xml.find(".//offer[@id='TO-152']")
assert offer.findtext("count") == "71"
print("/feeds/catalog.yml", json.dumps({"root": xml.tag, "id": offer.get("id"), "count": offer.findtext("count")}))
for name in ("catalog", "stock"):
    routes = get(f"feeds/{name}.csv", feed=True)
    assert routes.startswith(b"\xef\xbb\xbf")
    sheet = list(csv.DictReader(io.StringIO(routes.decode("utf-8-sig")), delimiter=";"))
    match = next(row for row in sheet if row["Код"] == "TO-152")
    assert match["Штрихкод"] == "0123456789012" and match["Остаток"] == "71"
    print(f"/feeds/{name}.csv", json.dumps({key: match[key] for key in ("Код", "Штрихкод", "Остаток")}, ensure_ascii=False))
