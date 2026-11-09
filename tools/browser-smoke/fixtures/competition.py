"""Synthetic fixture for an isolated competition browser preview only."""
from pathlib import Path
import argparse
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from sqlalchemy import create_engine,select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU,now
from apps.api.marketplace_work_models import MarketplaceAccount as Account,MarketplaceOffer as Offer,MarketplaceFact as Fact,MarketplaceStream as Stream
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database-url',default='sqlite:////tmp/foodautoteam-competition-browser.db')
args=parser.parse_args()
url=make_url(args.database_url)
if url.get_backend_name()!='sqlite' or not url.database or not Path(url.database).is_file():
 raise SystemExit('Start an isolated SQLite preview first, then pass its --database-url')
engine=create_engine(url)
with Session(engine) as db:
 sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
 for provider in ('wb','ozon','ym'):
  account=db.scalar(select(Account).where(Account.tenant_id=='demo',Account.provider==provider))
  if not account:account=Account(tenant_id='demo',provider=provider,account_key='9' if provider=='ym' else 'synthetic',label='Synthetic '+provider,secret_ref='env:'+provider);db.add(account);db.flush()
  if db.scalar(select(Offer).where(Offer.account_id==account.id,Offer.external_sku=='TEST-'+provider)):continue
  offer=Offer(tenant_id='demo',account_id=account.id,external_sku='TEST-'+provider,name='Конкурентный товар '+provider,sku_id=sku.id);db.add(offer)
  raw={'_market_recommendation':{'offer':{'offerId':'TEST-ym'},'recommendation':{'competitivenessThresholds':{'optimalPrice':{'value':450,'currencyId':'RUR'}}}}} if provider=='ym' else {'price_indexes':{'external_index_data':{'min_price':300},'self_marketplaces_index_data':{'min_price':300}}}
  db.add(Fact(tenant_id='demo',account_id=account.id,kind='prices',source_id='TEST-'+provider,external_sku='TEST-'+provider,day=now().date(),category='price',amount=500,raw=raw,payload_hash='synthetic',job_id='synthetic'))
  db.add(Stream(tenant_id='demo',account_id=account.id,kind='prices',interval_minutes=60,last_success_at=now()))
 db.commit()
print('Synthetic competition fixture ready')
