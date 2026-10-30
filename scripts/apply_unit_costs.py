"""Apply a unit economics workbook as confirmed product costs (same rules as the
«Расчёт себестоимости» upload screen).

Preview only by default; --apply writes and requires --from or an explicit
--whole-history choice. Needs DATABASE_URL (e.g. from .env.database):

  set -a; . ./.env.database; set +a
  .venv/bin/python scripts/apply_unit_costs.py FILE.xlsx [--sheet NAME] [--from 2026-10-01] [--apply]
"""
import argparse
import os
import sys
import uuid
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from apps.api.calculation_schemas import UnitCostApplyInput, UnitCostPreviewInput  # noqa: E402
from apps.api.services import unit_cost_upload as upload  # noqa: E402
from apps.api.services.calculation_import import read_file  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('file')
    parser.add_argument('--sheet')
    parser.add_argument('--from', dest='effective_on', type=date.fromisoformat)
    parser.add_argument('--whole-history', action='store_true', help='Явно применить цену ко всей истории продаж')
    parser.add_argument('--tenant', default='demo')
    parser.add_argument('--source', help='Ссылка или название документа; по умолчанию имя файла')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.effective_on and args.whole_history: parser.error('Выберите --from или --whole-history')
    if args.apply and not (args.effective_on or args.whole_history): parser.error('Для --apply нужна дата --from или --whole-history')
    path = Path(args.file)
    sheets = upload.detect(read_file(path.read_bytes(), path.name))
    sheet = next((s for s in sheets if s['name'] == args.sheet), None) if args.sheet else sheets[0]
    if sheet is None: sys.exit('Лист не найден. Есть: ' + ', '.join(s['name'] for s in sheets))
    user = {'id': 'system:unit-economics-upload', 'roles': ['head'], 'tenant_id': args.tenant, 'demo': False}
    with Session(create_engine(os.environ['DATABASE_URL'])) as db:
        report = upload.preview(db, user, UnitCostPreviewInput(sheet=sheet['name'], rows=sheet['rows'], effective_on=args.effective_on, whole_history=args.whole_history))
        print('Колонки: ' + ', '.join(f'{key}={value}' for key, value in sheet['columns'].items()))
        print(f"Лист «{sheet['name']}», действует с {report['effective_on']}: {report['summary']}")
        for item in report['items']:
            if item['state'] not in ('new', 'changed', 'same'): print(f"  {item['state']}: {item['code']} (строка {item['line']}) {item['name'][:60]}")
        codes = [item['code'] for item in report['items'] if item['state'] in ('new', 'changed')]
        if not args.apply or not codes:
            print('Ничего не записано.' if codes else 'Нет новых или изменённых цен.')
            return
        body = UnitCostApplyInput(sheet=sheet['name'], rows=sheet['rows'], effective_on=report['effective_on'], whole_history=args.whole_history,
            name='Юнит-экономика · ' + sheet['name'], source_ref=args.source or path.name, fingerprint=report['fingerprint'],
            note=f"Себестоимость из файла {path.name}, лист «{sheet['name']}», действует с {report['effective_on']}",
            request_key=uuid.uuid4(), codes=codes)
        result = upload.apply(db, user, body)
        db.commit()
        print(f"Сохранено товаров: {result['applied']}, действует с {result['effective_on']}.")


if __name__ == '__main__':
    main()
