"""Bounded registered label bookmarks; no external cabinet/credential authority."""
from datetime import date, timedelta
from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from ..workspace_models import SalesDay
from ..security import permissions
from .pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from .scoped_forecast import Scope, validate_scope
from .search import contains_text


def options(db, user, sku_id, mode, channel, q, limit, cursor, instant, zone, today):
    start=max(date(2000,1,1),date(today.year-2,1,1) if mode=='seasonal' else today-timedelta(days=365))
    digest=fingerprint('scoped-demand-options',user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),
        {'sku_id':sku_id,'mode':mode,'channel':channel,'q':q,'timezone':zone,'business_date':today.isoformat()})
    try:bookmark=decode(cursor,digest) if cursor is not None else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    query=select(SalesDay.channel,SalesDay.account).where(SalesDay.tenant_id==user['tenant_id'],SalesDay.sku_id==sku_id,
        SalesDay.day>=start,SalesDay.day<today,SalesDay.channel.in_(['WB','Ozon'])).distinct()
    if channel is not None:query=query.where(SalesDay.channel==channel)
    if q is not None:query=query.where(contains_text(db,(SalesDay.account,),q))
    if bookmark:
        pieces=bookmark.identity.split('|',1)
        if len(pieces)!=2:raise HTTPException(422,'Invalid registered-label bookmark')
        try:validate_scope(Scope(*pieces))
        except ValueError:raise HTTPException(422,'Invalid registered-label bookmark') from None
        query=query.where(or_(SalesDay.channel>pieces[0],and_(SalesDay.channel==pieces[0],SalesDay.account>pieces[1])))
    rows=db.execute(query.order_by(SalesDay.channel,SalesDay.account).limit(limit+1)).all()
    has_more=len(rows)>limit;rows=rows[:limit]
    for row in rows:
        try:validate_scope(Scope(row.channel,row.account))
        except ValueError:raise HTTPException(422,'Источник содержит неподдерживаемую метку; уточните зарегистрированные данные') from None
    next_cursor=None
    if rows and has_more:
        stamp=bookmark.as_of if bookmark else utc(instant)
        next_cursor=encode(Cursor(stamp,rows[-1].channel+'|'+rows[-1].account,stamp,digest))
    return {'items':[{'channel':row.channel,'manual_account_label':row.account} for row in rows],
        'next_cursor':next_cursor,'has_more':has_more,'limit':limit,'as_of':today.isoformat(),'business_timezone':zone,
        'window_from':start.isoformat(),'basis':'manual_recorded_labels_not_authenticated_cabinets','external_coverage_verified':False,
        'consistency':'current_registered_labels_not_frozen_snapshot','cursor_signed':False}
