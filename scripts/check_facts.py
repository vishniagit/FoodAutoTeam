"""Reconcile monthly facts against money_v2 on a P9-owned disposable copy."""
import argparse
import calendar
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
from sqlalchemy import create_engine, select, func, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from apps.api.main import app  # noqa: F401 -- register metadata without starting lifespan
from apps.api.report_models import FactSKUDay as Fact
from apps.api.services import facts_v3, money_v2


def copy_engine():
    raw=os.getenv('P9_TEST_DATABASE_URL'); directory=os.getenv('P9_TEST_CLUSTER_DIR')
    if not raw or not directory: raise RuntimeError('P9-owned disposable PostgreSQL is required')
    url=make_url(raw); data=Path(directory).resolve()
    if not (data.parent.parent==Path('/tmp') and data.parent.name.startswith('codex-P9-') and data.name=='data'
        and url.host=='127.0.0.1' and url.port!=5432 and url.database=='slimteam_p9' and url.username=='p9_validator'):
        raise RuntimeError('Refusing an unverified database')
    engine=create_engine(url)
    with engine.connect() as db:
        if Path(db.scalar(text('SHOW data_directory'))).resolve()!=data: raise RuntimeError('Unexpected PostgreSQL data directory')
    return engine


def check(db,tenant,since,until):
    user={'id':'p9-validator','tenant_id':tenant,'roles':['admin'],'demo':False}
    rows=[]
    for start,end in facts_v3.months(since,until):
        financial=money_v2.finance(db,user,start,end)
        operational=money_v2.sales(db,user,start,end)
        for provider in ('wb','ozon','ym'):
            finance=[p for p in financial['providers'] if p['provider']==provider]
            sales=[p for p in operational['providers'] if p['provider']==provider]
            expected={'revenue':sum((Decimal(p['revenue']) for p in finance),Decimal(0)),
                      'units':sum((Decimal(p['current']['units']) for p in sales),Decimal(0)),
                      'commission':-sum((Decimal(line['amount']) for p in finance for line in p['lines'] if line['key']=='commission'),Decimal(0))}
            actual=db.execute(select(*[func.sum(getattr(Fact,k)) for k in expected]).where(Fact.tenant_id==tenant,Fact.provider==provider,Fact.day>=start,Fact.day<=end)).one()
            for metric,value in zip(expected,actual):
                value=value if value is not None else Decimal(0)
                rows.append({'tenant':tenant,'month':str(start)[:7],'provider':provider,'metric':metric,
                    'money_v2':format(expected[metric],'.2f'),'fact_sku_day':format(value,'.2f'),'difference':format(value-expected[metric],'.2f'),
                    'basis':'money_v2.sales: sold_marketplace_units_before_returns' if metric=='units' else 'money_v2.finance',
                    'matched':value==expected[metric]})
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--since',type=date.fromisoformat,default=date(2026,9,1))
    parser.add_argument('--until',type=date.fromisoformat,default=date(2026,10,31))
    parser.add_argument('--tenant')
    parser.add_argument('--rebuild',action='store_true')
    args=parser.parse_args()
    if args.since.day!=1 or args.until.day!=calendar.monthrange(args.until.year,args.until.month)[1]: parser.error('Use full calendar months')
    engine=copy_engine()
    try:
        with Session(engine) as db:
            tenants=[args.tenant] if args.tenant else list(db.scalars(select(money_v2.Account.tenant_id).distinct()))
            if not tenants: raise RuntimeError('No marketplace accounts restored')
            for tenant in tenants:
                if args.rebuild:
                    facts_v3.rebuild(db,tenant,args.since,args.until); db.commit()
                rows=check(db,tenant,args.since,args.until)
                for row in rows: print(json.dumps(row,ensure_ascii=False),flush=True)
                if not all(row['matched'] for row in rows): return 1
        return 0
    finally: engine.dispose()


if __name__=='__main__': raise SystemExit(main())
