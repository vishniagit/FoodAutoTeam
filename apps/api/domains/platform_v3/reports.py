"""Authenticated P9 report builder, documents, dashboards and automations."""
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query as QueryParam
from ...security import actor, db_session
from ...report_models import SavedReport, Dashboard
from ... import report_schemas as s
from ...services import reports_v3 as reports, report_schedules, ai_jobs
from ...services.audit import log
from ...services import reports_v3_features as features
from ...services import reports_v3_dashboards as dashboards
from ...services import report_ask
from .export_schemas import Workbook

router=APIRouter(tags=['platform-reports'])


@router.post('/reports/export', response_model=Workbook)
def export_query(body:s.Query,view:Literal['table','pivot']|None=None,
                 table_id:str|None=QueryParam(None,max_length=160,pattern=r'^[A-Za-z0-9_.:-]+$'),
                 user=Depends(actor),db=Depends(db_session)):
    from ...services.platform_exports import report_export
    return report_export(db,user,query=body,view=view,table_id=table_id).json()


@router.post('/reports/{identity}/export', response_model=Workbook)
def export_report(identity:str,view:Literal['table','pivot']|None=None,user=Depends(actor),db=Depends(db_session)):
    from ...services.platform_exports import report_export
    return report_export(db,user,identity=identity,view=view).json()


@router.post('/dashboards/{identity}/export', response_model=Workbook)
def export_dashboard(identity:str,view:Literal['visible']|None=None,user=Depends(actor),db=Depends(db_session)):
    from ...services.platform_exports import report_export
    return report_export(db,user,identity=identity,dashboard=True,view=view).json()


@router.get('/reports/catalog',response_model=s.Catalog)
def catalog(source: str='system',user=Depends(actor),db=Depends(db_session)):
    return reports.catalog(db,user,source)


@router.post('/reports/query',response_model=s.QueryResult)
def query(body:s.Query,user=Depends(actor),db=Depends(db_session)):
    from ...services import attention_rules
    return attention_rules.annotate_report(db, user, attention_rules.read(db, user), reports.execute(db, user, body), body.filters)


@router.post('/reports/query-batch',response_model=s.BatchResult)
def query_batch(body:s.BatchRequest,user=Depends(actor),db=Depends(db_session)):
    return dashboards.batch(db,user,body)


@router.post('/reports/ask',response_model=s.AskResult,status_code=202)
def ask(body:s.AskRequest,user=Depends(actor),db=Depends(db_session)):
    job,_=report_ask.ask(db,user,body.question,body.request_key)
    result=report_ask.present(db,user,job); db.commit(); return result


@router.get('/reports/ask/{job_id}',response_model=s.AskResult)
def ask_status(job_id:str,user=Depends(actor),db=Depends(db_session)):
    job=ai_jobs.visible(db,user,job_id)
    if job.task_code!='nl_report_query': raise HTTPException(404,'Вопрос не найден')
    return report_ask.present(db,user,job)


@router.post('/reports/chart-guidance', response_model=s.ChartGuidance)
def chart_guidance(body: s.ChartGuidanceRequest, user=Depends(actor), db=Depends(db_session)):
    return features.chart_guidance(db,user,body)


@router.get('/reports/filter-values', response_model=s.FilterChoices)
def filter_values(dimension: str, since: date, until: date, source: str='system', user=Depends(actor), db=Depends(db_session)):
    return features.filter_values(db,user,source,dimension,since,until)


@router.get('/reports/schedule-options',response_model=s.ScheduleOptions)
def schedule_options(user=Depends(actor)):
    reports.authorize(user)
    report_schedules.config.authorize(user)
    connection=report_schedules.config.connection(user['tenant_id'])
    return {key:connection[key] for key in ('ready','destinations')}


@router.get('/reports',response_model=s.Documents)
def list_reports(user=Depends(actor),db=Depends(db_session)):
    return reports.listing(db,user,SavedReport)


@router.post('/reports',response_model=s.Document,status_code=201)
def create_report(body:s.ReportCreate,user=Depends(actor),db=Depends(db_session)):
    result=reports.save(db,user,SavedReport,body); db.commit(); return result


@router.get('/reports/{identity}',response_model=s.Document)
def report(identity:str,user=Depends(actor),db=Depends(db_session)):
    return reports.present(reports.document(db,user,SavedReport,identity))


@router.put('/reports/{identity}',response_model=s.Document)
def update_report(identity:str,body:s.ReportUpdate,user=Depends(actor),db=Depends(db_session)):
    result=reports.save(db,user,SavedReport,body,identity); db.commit(); return result


@router.delete('/reports/{identity}',response_model=s.Version)
def delete_report(identity:str,body:s.Version,user=Depends(actor),db=Depends(db_session)):
    reports.remove(db,user,SavedReport,identity,body.version); db.commit(); return {'version':body.version+1}


@router.get('/reports/{identity}/summaries', response_model=s.SummaryHistory)
def summaries(identity: str, user=Depends(actor), db=Depends(db_session)):
    return features.summaries(db,user,identity)


@router.get('/reports/{identity}/summary-estimate', response_model=s.AIEstimate)
def summary_estimate(identity: str, user=Depends(actor), db=Depends(db_session)):
    reports.document(db,user,SavedReport,identity)
    return features.estimate(db,user,'report_summary')


@router.post('/reports/{identity}/summary',response_model=s.SummaryResult,status_code=202)
def summary(identity:str,body:s.SummaryRequest,user=Depends(actor),db=Depends(db_session)):
    obj=reports.document(db,user,SavedReport,identity)
    job=ai_jobs.enqueue(db,user,'report_summary',identity+':'+str(obj.version),'report:'+ai_jobs.user_key(user['id'])+':'+str(body.request_key))
    log(db,user,'ai.job_requested',{'job_id':job.id,'task_code':job.task_code,'report_id':identity})
    log(db,user,'reports.summary_requested',{'job_id':job.id,'report_id':identity,'query':obj.query,'version':obj.version})
    db.commit(); return ai_jobs.present(job)


@router.get('/reports/{identity}/summary/{job_id}',response_model=s.SummaryResult)
def summary_status(identity:str,job_id:str,user=Depends(actor),db=Depends(db_session)):
    reports.document(db,user,SavedReport,identity)
    job=ai_jobs.visible(db,user,job_id)
    if job.task_code!='report_summary' or job.subject_id.rsplit(':',1)[0]!=identity:
        from fastapi import HTTPException
        raise HTTPException(404,'ИИ-вывод не найден')
    # Recheck the current report source/ACL, including financial and payroll fields.
    obj=reports.document(db,user,SavedReport,identity)
    reports.validate(db,user,s.Query.model_validate(obj.query))
    return ai_jobs.present(job)


@router.get('/reports/{identity}/deliveries', response_model=s.Deliveries)
def deliveries(identity: str, user=Depends(actor), db=Depends(db_session)):
    return features.deliveries(db,user,identity)


@router.get('/reports/{identity}/delivery-preview', response_model=s.DeliveryPreview)
def delivery_preview(identity: str, user=Depends(actor), db=Depends(db_session)):
    return features.delivery_preview(db,user,identity)


@router.post('/reports/{identity}/test-delivery', response_model=s.Deliveries)
def test_delivery(identity: str, body: s.TestDeliveryRequest, user=Depends(actor), db=Depends(db_session)):
    return features.test_delivery(db,user,identity,body.request_key,body.version)


@router.get('/reports/{identity}/schedule',response_model=s.ScheduleResult)
def schedule(identity:str,user=Depends(actor),db=Depends(db_session)):
    return report_schedules.get(db,user,identity)


@router.put('/reports/{identity}/schedule',response_model=s.ScheduleResult)
def save_schedule(identity:str,body:s.Schedule,user=Depends(actor),db=Depends(db_session)):
    result=report_schedules.save(db,user,identity,body); db.commit(); return result


@router.get('/dashboards/starters',response_model=s.Starters)
def dashboard_starters(user=Depends(actor),db=Depends(db_session)):
    return dashboards.starters(db,user)


@router.post('/dashboards/starters/{key}',response_model=s.Document,status_code=201)
def create_dashboard_starter(key:str,user=Depends(actor),db=Depends(db_session)):
    result=dashboards.create_starter(db,user,key); db.commit(); return result


@router.post('/dashboards/{identity}/data',response_model=s.DashboardData)
def dashboard_data(identity:str,body:s.DashboardDataRequest,user=Depends(actor),db=Depends(db_session)):
    return dashboards.dashboard_data(db,user,identity,body.period)


@router.get('/dashboards',response_model=s.Documents)
def list_dashboards(user=Depends(actor),db=Depends(db_session)):
    return reports.listing(db,user,Dashboard)


@router.post('/dashboards',response_model=s.Document,status_code=201)
def create_dashboard(body:s.DashboardCreate,user=Depends(actor),db=Depends(db_session)):
    result=reports.save(db,user,Dashboard,body); db.commit(); return result


@router.get('/dashboards/{identity}',response_model=s.Document)
def dashboard(identity:str,user=Depends(actor),db=Depends(db_session)):
    return reports.present(reports.document(db,user,Dashboard,identity,check_widgets=False))


@router.put('/dashboards/{identity}',response_model=s.Document)
def update_dashboard(identity:str,body:s.DashboardUpdate,user=Depends(actor),db=Depends(db_session)):
    result=reports.save(db,user,Dashboard,body,identity); db.commit(); return result


@router.delete('/dashboards/{identity}',response_model=s.Version)
def delete_dashboard(identity:str,body:s.Version,user=Depends(actor),db=Depends(db_session)):
    reports.remove(db,user,Dashboard,identity,body.version); db.commit(); return {'version':body.version+1}
