"""Bound request bytes before JSON/file parsing, including chunked bodies."""
import re
from typing import Mapping
from starlette.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp,Scope,Receive,Send,Message
from . import onec_attempts
from .request_path import app_path

DEFAULT_LIMIT=12*1024*1024  # Includes base64 overhead for the existing 8 MiB PNG limit.


def body_limit_from_env(environ:Mapping[str,str])->int:
    value=environ.get('API_MAX_REQUEST_BYTES',str(DEFAULT_LIMIT))
    if not re.fullmatch(r'[0-9]{1,8}',value):raise ValueError('API_MAX_REQUEST_BYTES must be a bounded integer')
    limit=int(value)
    if not 1024<=limit<=32*1024*1024:raise ValueError('API_MAX_REQUEST_BYTES must be 1024..33554432')
    return limit


class RequestBodyLimitMiddleware:
    def __init__(self,app:ASGIApp)->None:self.app=app

    async def __call__(self,scope:Scope,receive:Receive,send:Send)->None:
        if scope['type']!='http':
            await self.app(scope,receive,send);return
        application=scope.get('app')
        limit:object=getattr(getattr(application,'state',None),'request_body_limit',DEFAULT_LIMIT)
        if app_path(scope).startswith(('/product-documents', '/v3/products/catalog/documents', '/v3/imports/')) and scope.get('method') in {'POST','PUT'}:
            limit=getattr(getattr(application,'state',None),'document_upload_body_limit',limit)
        if not isinstance(limit,int) or isinstance(limit,bool) or not 1024<=limit<=32*1024*1024:
            await self.reject(scope,receive,send,503,'Контроль размера запроса недоступен');return
        lengths=[value for name,value in scope.get('headers',[]) if name.lower()==b'content-length']
        if len(lengths)>1 or any(not re.fullmatch(rb'[0-9]{1,12}',value) for value in lengths):
            await self.reject(scope,receive,send,400,'Некорректная длина запроса');return
        declared=int(lengths[0]) if lengths else None
        if declared is not None and declared>limit:
            await self.reject(scope,receive,send,413,'Размер запроса превышает допустимый предел',declared);return
        data=bytearray()
        while True:
            message=await receive()
            if message['type']=='http.disconnect':
                # Complete the middleware contract so the disconnect reaches HTTP
                # metrics as 499. The ASGI server drops the response on the closed socket.
                await Response(status_code=499)(scope,receive,send)
                return
            if message['type']!='http.request':continue
            chunk=message.get('body',b'')
            if len(data)+len(chunk)>limit:
                await self.reject(scope,receive,send,413,'Размер запроса превышает допустимый предел',declared or len(data)+len(chunk));return
            data.extend(chunk)
            if not message.get('more_body',False):break
        if declared is not None and len(data)!=declared:
            await self.reject(scope,receive,send,400,'Длина запроса не совпадает с содержимым',len(data));return
        delivered=False

        async def replay()->Message:
            nonlocal delivered
            if not delivered:
                delivered=True
                return {'type':'http.request','body':bytes(data),'more_body':False}
            return await receive()

        await self.app(scope,replay,send)

    @staticmethod
    async def reject(scope:Scope,receive:Receive,send:Send,status:int,detail:str,size_bytes:int|None=None)->None:
        headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}
        if onec_attempts.is_push(scope):
            code={400:'invalid_content_length', 413:'payload_too_large', 503:'body_limit_unavailable'}[status]
            await run_in_threadpool(onec_attempts.transport_rejection, scope, status, code, detail, size_bytes)
            response=onec_attempts.error(status,code,detail,headers)
        else:
            response=JSONResponse({'detail':detail},status_code=status,headers=headers)
        await response(scope,receive,send)
