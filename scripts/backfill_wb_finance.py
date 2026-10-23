"""Queue bounded history behind the active Finance API capture; never bypass limits."""
import argparse
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceJob as Job
from apps.api.services.marketplace_work import account_key, queue_finance_history


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tenant',required=True)
    parser.add_argument('--since',type=date.fromisoformat,required=True)
    parser.add_argument('--until',type=date.fromisoformat,required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if args.since>args.until or (args.until-args.since).days>365:parser.error('Нужен период до 366 дней')
    engine=create_engine(os.environ['DATABASE_URL'],pool_pre_ping=True)
    with Session(engine) as db:
        account=db.scalar(select(Account).where(Account.tenant_id==args.tenant,Account.provider=='wb',Account.account_key==account_key('wb')))
        if not account:raise SystemExit('Не найден настроенный кабинет WB этой организации')
        windows=[];cursor=args.since
        while cursor<=args.until:
            end=min(args.until,cursor+timedelta(days=30));windows.append({'since':str(cursor),'until':str(end)});cursor=end+timedelta(days=1)
        result={'applied':args.apply,'windows':windows}
        if args.apply:
            ids=queue_finance_history(db,{'id':'owner:codex','tenant_id':args.tenant,'roles':['head']},account.id,args.since,args.until)
            db.commit();result['created']=len(ids)
        result['pending']=db.scalar(select(Job.id).where(Job.tenant_id==args.tenant,Job.account_id==account.id,Job.kind=='finance',Job.status=='scheduled').limit(1)) is not None
        print(json.dumps(result,ensure_ascii=False))
    engine.dispose()


if __name__=='__main__':main()
