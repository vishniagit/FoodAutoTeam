"""Native PostgreSQL import concurrency in the disposable schema fixture."""
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select,func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from apps.api.main import seed
from apps.api.competition_models import CompetitionWatch as Watch,CompetitionObservation as Observation
from apps.api.marketplace_work_models import MarketplaceAccount as Account,MarketplaceOffer as Offer
from apps.api.domains.competition import CompetitionImportInput,CompetitionImportApply
from apps.api.services import competition,competition_import
from test_postgres import postgres
from test_competition_import import file,row


def test_postgres_concurrent_repeated_import_and_window_history(postgres):
    user={'id':'test','tenant_id':'demo','roles':['head']}
    with Session(postgres) as db:
        seed(db)
        account=Account(tenant_id='demo',provider='wb',account_key='native-fixture',label='Fixture',secret_ref='fixture');db.add(account);db.flush()
        db.add(Offer(tenant_id='demo',account_id=account.id,external_sku='A',name='Native granola'));db.commit()
        body=CompetitionImportInput(**file([row()]));checked,_=competition_import.preview(db,user,body)
    request=CompetitionImportApply(**body.model_dump(),preview_hash=checked['preview_hash'])
    def load(_):
        with Session(postgres) as db:
            try:
                result=competition_import.apply(db,user,request);db.commit();return result['created']
            except IntegrityError:db.rollback();return 0
    with ThreadPoolExecutor(max_workers=2) as pool:assert sum(pool.map(load,range(2)))==1
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(Watch))==1
        assert db.scalar(select(func.count()).select_from(Observation))==1
        assert competition_import.apply(db,user,request)['created']==0
        result=competition.overview(db,user)
        assert result['items'][0]['watches'][0]['latest']['source']=='file'
        assert result['items'][0]['watches'][0]['gap_percent']=='25.0'
