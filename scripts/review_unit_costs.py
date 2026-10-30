"""Reconcile every cost sheet with the catalog; never confirm or publish prices.

Default: PostgreSQL READ ONLY. --save-review stores source evidence in the review
queue, with a cost/catalog invariant checked before committing. JSON/CSV outputs
contain review fields only, without raw supplier contacts or banking evidence.
"""
import argparse
import csv
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps.api.models import SKU
from apps.api.calculation_models import ProductCostVersion
from apps.api.domains.calculation_center import ImportInput
from apps.api.services import calculation_center as center
from apps.api.services.calculation_import import read_file, normalize
from apps.api.services.unit_cost_workbook import detect
from apps.api.services.unit_cost_review import reconcile


def catalog_basis(db, tenant):
    return list(db.execute(select(SKU.id, SKU.cost, SKU.price, SKU.version, SKU.status).where(SKU.tenant_id == tenant).order_by(SKU.id))), db.scalar(
        select(func.count()).select_from(ProductCostVersion).where(ProductCostVersion.tenant_id == tenant))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('file', type=Path)
    parser.add_argument('--database-env', type=Path, default=ROOT / '.env.database')
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--source', required=True)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--csv', type=Path)
    parser.add_argument('--save-review', action='store_true')
    args = parser.parse_args()
    config = {}
    for line in args.database_env.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            config[key.strip()] = value.strip().strip('\"\'')
    content = args.file.read_bytes()
    book = read_file(content, args.file.name)
    sheets = detect(book)
    user = {'id': 'system:unit-cost-review', 'tenant_id': args.tenant, 'roles': ['head'], 'demo': False}
    with Session(create_engine(config['DATABASE_URL'])) as db:
        if not args.save_review and db.get_bind().dialect.name == 'postgresql': db.connection().exec_driver_sql('SET TRANSACTION READ ONLY')
        before = catalog_basis(db, args.tenant)
        report = reconcile(db, user, book, sheets)
        report.update(source_ref=args.source, source_sha256=sha256(content).hexdigest(),
            columns=[{k: sheet[k] for k in ('name', 'header_line', 'columns', 'warnings')} for sheet in sheets])
        if args.save_review:
            rows = normalize(book)
            issues = defaultdict(list)
            for check in report['checks']: issues[check['sheet'], check['line']].append(check['message'])
            for row in rows:
                row['issues'] = list(dict.fromkeys([*row['issues'], *issues[row['sheet'], row['source_line']]]))
            result = center.import_save(db, user, ImportInput(name='Юнит-экономика · сверка ' + report['today'],
                source_ref=args.source, rows=rows, metadata={'reader': 'unit-cost-review-v1', 'captured_on': report['today'],
                    'source_sha256': report['source_sha256'], 'prices_confirmed': False, 'original_formulas_recalculated': False,
                    'missing_active': len(report['missing']), 'changed_active': len(report['changed']),
                    'checks': dict(Counter(c['kind'] for c in report['checks']))}))
            db.flush()
            if catalog_basis(db, args.tenant) != before: raise RuntimeError('Сверка не должна менять каталог или версии себестоимости')
            db.commit()
            report['review_import'] = {k: result[k] for k in ('id', 'unchanged') if k in result}
        else: db.rollback()
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open('w', encoding='utf-8-sig', newline='') as out:
            fields = ['Код SKU', 'Товар', 'Статус сверки', 'В проекте RUB', 'Лист', 'Строка', 'Ячейка', 'Товар источника', 'Кандидат RUB', 'Формула', 'Конфликт', 'Подтверждено']
            writer = csv.DictWriter(out, fieldnames=fields, delimiter=';', lineterminator='\n'); writer.writeheader()
            for item in [*report['missing'], *report['changed']]:
                for candidate in item['candidates'] or [{}]:
                    writer.writerow(dict(zip(fields, [item['code'], item['name'], item['state'], item['current'],
                        candidate.get('sheet'), candidate.get('line'), candidate.get('cost_cell'), candidate.get('name'),
                        candidate.get('cost'), candidate.get('formula'), candidate.get('conflict'), 'Нет'])))
    print(json.dumps({'active': report['active'], 'missing': len(report['missing']), 'changed': len(report['changed']),
        'unmatched_rows': len(report['unmatched']), 'checks': dict(Counter(c['kind'] for c in report['checks'])),
        'prices_confirmed': False, 'review_import': report.get('review_import')}, ensure_ascii=False))


if __name__ == '__main__': main()
