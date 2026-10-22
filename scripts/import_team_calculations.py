"""Load audited local team workbook snapshots into the review queue.

Default is a read-only preview. --apply persists sources only; it does not
confirm prices, create orders or change catalog identities/statuses.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps.api.database import require_current_schema
from apps.api.domains.calculation_center import ImportInput
from apps.api.services.calculation_import import normalize
from apps.api.services.calculation_center import import_preview, import_save
from apps.api.services.calculation_center import save_cost, business_today
from apps.api.calculation_models import ProductCostVersion
from apps.api.calculation_schemas import CalculationCostInput
from apps.api.models import SKU

SOURCES = [
    ('01', 'Бюджет, закупки и производители', '19Ht20sFn7zjRpRzZvLX4FgQA62E-dPuyaJ3RhV-VMkk'),
    ('02', 'Юнит-экономика и себестоимость', '1Ag1w0nsmzOVDqskOUKqqPvY0elExr5TH'),
    ('03', 'Дегустации и кандидаты', '1duqksWx2BLhl2gU9XjRZmoB67s32vBON'),
    ('04', 'Дегустации и план команды', '1VKmGBN-YZRn17smigW8k4hqvwk-xZslg04B3Se5H4hE'),
    ('05', 'Витрина WB', '1_H6gwfNhW6yDOivPqlU6i-L67rip_JFIcm4Eu7JPtEc'),
    ('06', 'Витрина Ozon', '1Z1OWOILyC3qAXWP9uvD7hPWmIwhFV3XE4FV72OLJWEM'),
    ('07', 'Классификатор и ассортиментный портфель', '1XGu3JipBuDky-qELKetBt0zmh4VcbItw'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, required=True, help='Local audited 01.json … 07.json workbook snapshots')
    parser.add_argument('--database-env', type=Path, default=ROOT / '.env.database')
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--captured-on', required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--seed-plans', action='store_true', help='Prepare unconfirmed current scenarios for unique exact SKU codes; never publish SKU.cost')
    args = parser.parse_args()
    config = {}
    for line in args.database_env.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            config[key.strip()] = value.strip().strip('"\'')
    engine = create_engine(config['DATABASE_URL'])
    require_current_schema(engine)
    user = {'id': 'system:team-documents-import', 'tenant_id': args.tenant, 'roles': ['head']}
    reports = []
    for number, name, identity in SOURCES:
        path = args.source_dir / (number + '.json')
        workbook = json.loads(path.read_text())
        body = ImportInput(name=name, source_ref='https://docs.google.com/spreadsheets/d/' + identity + '/edit',
                           rows=normalize(workbook), metadata={'captured_on': args.captured_on,
                           'source_sha256': sha256(path.read_bytes()).hexdigest(), 'sheets': len(workbook['sheets']),
                           'original_workbook': number + '.xlsx', 'original_formulas_recalculated': False,
                           'prices_confirmed': False})
        with Session(engine) as db:
            if not args.apply and db.get_bind().dialect.name == 'postgresql': db.connection().exec_driver_sql('SET TRANSACTION READ ONLY')
            result = import_save(db, user, body) if args.apply else import_preview(db, user, body)
            if args.apply: db.commit()
            else: db.rollback()
        report = {'name': name, 'rows': len(body.rows), **{k: v for k, v in result.items() if k in ('id', 'matched', 'unchanged', 'kinds')}}
        reports.append(report)
        print(json.dumps(report, ensure_ascii=False), flush=True)
    print(json.dumps({'applied': args.apply, 'documents': len(reports), 'rows': sum(r['rows'] for r in reports)}, ensure_ascii=False))
    if args.seed_plans:
        from collections import Counter
        from decimal import Decimal
        from uuid import uuid5, NAMESPACE_URL
        entries = [r for r in normalize(json.loads((args.source_dir/'02.json').read_text())) if r['kind']=='cost' and r['code']]
        counts = Counter(r['code'] for r in entries)
        prepared = skipped = 0
        with Session(engine) as db:
            products = {s.code:s for s in db.scalars(select(SKU).where(SKU.tenant_id==args.tenant, SKU.status=='active'))}
            for entry in entries:
                sku = products.get(entry['code'])
                if not sku or counts[entry['code']]!=1 or entry.get('product_status')=='выведен' or not entry.get('cost') or Decimal(entry['cost'])<=0:
                    continue
                if db.scalar(select(ProductCostVersion.id).where(ProductCostVersion.tenant_id==args.tenant, ProductCostVersion.sku_id==sku.id).limit(1)):
                    skipped += 1; continue
                source = 'План из юнит-таблицы, лист '+entry['sheet']+', строка '+str(entry['source_line'])+'. Период и единица требуют сверки.'
                body = CalculationCostInput.model_validate({'expected_version':0, 'effective_on':str(business_today(db,args.tenant)),
                    'state':'planned', 'unit':'Единица продажи SKU '+sku.code, 'source_ref':source,
                    'request_key':str(uuid5(NAMESPACE_URL,'team-cost-plan:'+args.tenant+':'+sku.id+':'+args.captured_on)),
                    'lines':[{'label':sku.name, 'kind':'product', 'quantity':'1', 'unit_price':str(Decimal(entry['cost']).quantize(Decimal('.000001'))),
                              'unit':'Единица продажи SKU '+sku.code, 'source_ref':source}]})
                if args.apply: save_cost(db,user,sku.id,body)
                prepared += 1
            if args.apply: db.commit()
            else: db.rollback()
        print(json.dumps({'unconfirmed_cost_scenarios':prepared,'existing_costs_skipped':skipped,'catalog_costs_changed':False},ensure_ascii=False))
    engine.dispose()


if __name__ == '__main__': main()
