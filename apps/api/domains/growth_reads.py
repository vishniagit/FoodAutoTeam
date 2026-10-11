"""Unregistered additive bounded growth reads; original mutation ACL unchanged."""
from typing import Literal
from fastapi import APIRouter,Depends,Query,Response
from ..security import db_session,actor
from ..services import growth_reads as service
from .paged_lists import clean_search

router=APIRouter(tags=['growth-bounded-reads'])

def filters(status,channel,sku_id,q):return {'status':status,'channel':channel,'sku_id':sku_id,'q':clean_search(q)}

def list_handler(kind):
    def handler(response:Response,status:str|None=Query(None,min_length=1,max_length=40),channel:Literal['WB','Ozon']|None=None,
                sku_id:str|None=Query(None,min_length=1,max_length=128),q:str|None=Query(None,min_length=1,max_length=120),
                limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
        result=service.paged(db,user,kind,filters(status,channel,sku_id,q),limit,cursor);response.headers['Cache-Control']='no-store';return result
    return handler

def summary_handler(kind):
    def handler(response:Response,status:str|None=Query(None,min_length=1,max_length=40),channel:Literal['WB','Ozon']|None=None,
                sku_id:str|None=Query(None,min_length=1,max_length=128),q:str|None=Query(None,min_length=1,max_length=120),user=Depends(actor),db=Depends(db_session)):
        result=service.summary(db,user,kind,filters(status,channel,sku_id,q));response.headers['Cache-Control']='no-store';return result
    return handler

def detail_handler(kind):
    def handler(identity:str,response:Response,user=Depends(actor),db=Depends(db_session)):
        result=service.exact(db,user,kind,identity);response.headers['Cache-Control']='no-store';return result
    return handler

for kind in service.KINDS:
    router.add_api_route('/'+kind+'-page',list_handler(kind),methods=['GET'],name='growth_'+kind+'_page')
    router.add_api_route('/growth-read/'+kind+'/summary',summary_handler(kind),methods=['GET'],name='growth_'+kind+'_summary')
    router.add_api_route('/growth-read/'+kind+'/{identity}',detail_handler(kind),methods=['GET'],name='growth_'+kind+'_detail')
