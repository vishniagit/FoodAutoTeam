"""Durable bounded oldest-attempt-first local SKU signal collection."""
from datetime import timedelta
from sqlalchemy import select, update, or_, text
from sqlalchemy.orm import Session
from ..models import now
from ..signal_models import SalesSignalPolicy
from .sales_signals import record
from .pagination import utc
from .queue_health import error_code

MIN_INTERVAL_SECONDS=60


def tick(engine,instant=None,limit=100):
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('Signal batch limit 1..100 required')
    instant=utc(instant or now());cutoff=instant-timedelta(seconds=MIN_INTERVAL_SECONDS)
    with Session(engine) as db:
        candidates=db.execute(select(SalesSignalPolicy.id,SalesSignalPolicy.tenant_id,SalesSignalPolicy.version,SalesSignalPolicy.last_scan_attempt_at).where(
            SalesSignalPolicy.enabled==True,or_(SalesSignalPolicy.last_scan_attempt_at.is_(None),SalesSignalPolicy.last_scan_attempt_at<=cutoff))
            .order_by(SalesSignalPolicy.last_scan_attempt_at.asc().nullsfirst(),SalesSignalPolicy.id).limit(limit+1)).mappings().all()
    processed=failed=created=skipped=0;codes={}
    for candidate in candidates[:limit]:
        previous=candidate['last_scan_attempt_at']
        expected=utc(previous) if previous else None
        try:
            with Session(engine) as db:
                if engine.dialect.name=='sqlite':db.execute(text('UPDATE sales_signal_policies SET id=id WHERE 0=1'))
                policy=db.scalar(select(SalesSignalPolicy).where(SalesSignalPolicy.id==candidate['id'],SalesSignalPolicy.tenant_id==candidate['tenant_id']).with_for_update(skip_locked=True))
                actual=utc(policy.last_scan_attempt_at) if policy and policy.last_scan_attempt_at else None
                if not policy or not policy.enabled or policy.version!=candidate['version'] or actual!=expected:
                    skipped+=1;continue
                result=record(db,{'id':'system:sales-signals','tenant_id':policy.tenant_id,'roles':['head']},policy.sku_id,instant)
                policy.last_scan_attempt_at=instant;db.commit();processed+=1;created+=result['created']
        except Exception as error:
            failed+=1;code=error_code(error);codes[code]=codes.get(code,0)+1
            # Failed business work already rolled back. Timestamp CAS prevents a
            # poison policy monopolizing batches without overwriting config edits.
            try:
                with Session(engine) as db:
                    condition=SalesSignalPolicy.last_scan_attempt_at.is_(None) if previous is None else SalesSignalPolicy.last_scan_attempt_at==previous
                    db.execute(update(SalesSignalPolicy).where(SalesSignalPolicy.id==candidate['id'],SalesSignalPolicy.tenant_id==candidate['tenant_id'],
                        SalesSignalPolicy.version==candidate['version'],SalesSignalPolicy.enabled==True,condition).values(last_scan_attempt_at=instant),execution_options={'synchronize_session':False})
                    db.commit()
            except Exception as mark_error:
                mark_code=error_code(mark_error);codes[mark_code]=codes.get(mark_code,0)+1
    return {'processed':processed,'failed':failed,'created':created,'skipped':skipped,'error_codes':codes,'has_more':len(candidates)>limit,'limit':limit,'minimum_interval_seconds':MIN_INTERVAL_SECONDS,'external_writes':0}
