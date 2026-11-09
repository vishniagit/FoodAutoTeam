import hashlib
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Notification, now
from ..workspace_models import IntegrationAccount, Receipt
from .operations import exception_task, resolve_task
from .queue_health import process_batch
from .rfq import rfq_scan
from .quality_expiry import scan_quality_expiry, handler_quality_expiry_event, EVENT_TYPE


def _handle_event(db, event):
    if event.event_type == 'pnl.validation.requested':
        from .pnl_validation import handle
        handle(db, event)
        return
    if event.event_type == EVENT_TYPE:
        handler_quality_expiry_event(db, event)
        return
    role = {'payout.mismatch': 'finance', 'finance.report_loaded': 'finance', 'supply.delayed': 'buyer', 'receipt.created': 'buyer', 'review.negative_received': 'marketplace_manager', 'sku.created': 'product_manager'}.get(event.event_type)
    if role:
        titles = {'payout.mismatch': 'Обнаружено расхождение выплаты', 'finance.report_loaded': 'Финансовый отчёт загружен; проверьте P&L', 'supply.delayed': 'Изменился срок поставки', 'receipt.created': 'Сохранён акт приёмки', 'review.negative_received': 'Получен негативный отзыв', 'sku.created': 'Создан товар в справочнике'}
        object_key=next((str(event.payload[k]) for k in ('reference','batch_id','order_id','review_id','sku_id') if k in event.payload),event.id)
        group_key=hashlib.sha256((event.event_type+':'+object_key).encode()).hexdigest()
        previous=db.scalar(select(Notification).where(Notification.tenant_id==event.tenant_id,Notification.kind=='event',Notification.role==role,Notification.object_ref.like(group_key+':%'),Notification.created_at>=now()-timedelta(minutes=10)).order_by(Notification.created_at.desc()).with_for_update())
        if previous:
            previous.event_count+=1
            previous.last_event_at=now()
        else:
            db.add(Notification(tenant_id=event.tenant_id, kind='event', object_ref=group_key+':'+event.id, role=role, title=titles[event.event_type]))


def operations_delivery_tick(engine):
    with Session(engine) as db:
        result = process_batch(db, _handle_event)
        db.commit()
        return result


def operations_scan_tick(engine):
    with Session(engine) as db:
        today = now().date()
        for receipt in db.scalars(select(Receipt)):
            days = (receipt.expires_on - today).days
            if receipt.remaining > 0 and days <= 30:
                exception_task(db, receipt.tenant_id, 'lot_expiring', receipt.id,
                    f'Партия {receipt.lot}: остаток {receipt.remaining}, до окончания {days} дней', 'logistician')
            else:
                resolve_task(db, receipt.tenant_id, 'lot_expiring', receipt.id)
        scan_quality_expiry(db)
        rfq_scan(db)
        for account in db.scalars(select(IntegrationAccount)):
            if account.expires_at:
                days = (account.expires_at.replace(tzinfo=now().tzinfo) - now()).days
                if days <= 21:
                    exception_task(db, account.tenant_id, 'token_expiring', account.id, f'Доступ {account.name}: до истечения {days} дней', 'admin')
                else: resolve_task(db, account.tenant_id, 'token_expiring', account.id)
        db.commit()


def operations_tick(engine):
    """Compatibility entry point: delivery commits independently of scanners."""
    result = operations_delivery_tick(engine)
    operations_scan_tick(engine)
    return result['processed']
