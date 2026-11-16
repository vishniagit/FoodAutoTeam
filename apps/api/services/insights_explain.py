"""Persisted, personal, permission-checked numerical context for change_explain."""
import json
import re
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select
from ..models import Audit
from ..ai_job_models import AIJob
from ..report_schemas import Strict
from . import insights_v3 as insights, reports_v3 as reports
from .audit import log


class ExplanationFactor(Strict):
    key: str = Field(max_length=40)
    text: str = Field(max_length=400)


class ExplanationAction(Strict):
    kind: str = Field(max_length=40)
    text: str = Field(max_length=200)


class Explanation(Strict):
    summary: str = Field(min_length=1, max_length=400)
    factors: list[ExplanationFactor] = Field(max_length=5)
    actions: list[ExplanationAction] = Field(max_length=5)


def context(db, user, subject):
    event = db.scalar(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.actor == user['id'],
        Audit.action == 'insights.explain_context', Audit.detail['subject'].as_string() == subject).order_by(Audit.created_at.desc()))
    if event is None: raise HTTPException(404, 'Контекст объяснения не найден')
    return event.detail


def source(db, user, subject):
    from .report_summary import fresh_user
    user = fresh_user(db, user)
    reports.authorize(user)
    ctx = context(db, user, subject)
    if ctx['monetary'] and not reports.money_allowed(user):
        raise HTTPException(403, 'Доступ к финансовому объяснению отозван')
    # Verify SKU visibility again; historical numbers stay frozen in the audit.
    insights.parameters(db, user, **ctx['params'])
    return ctx['facts']


def allowed_numbers(facts):
    values = set()
    def visit(obj):
        if isinstance(obj, dict):
            for value in obj.values(): visit(value)
        elif isinstance(obj, list):
            for value in obj: visit(value)
        elif isinstance(obj, str) and re.fullmatch(r'-?\d+(?:\.\d+)?', obj):
            number = Decimal(obj)
            values.update(number.quantize(Decimal(q), rounding=ROUND_HALF_UP) for q in ('1', '.1', '.01'))
            values.add(number)
    visit(facts)
    return values


def validate_output(facts, output):
    allowed = allowed_numbers(facts)
    # Keep grouping intact: 1 234,50 is one number, not two.
    text = json.dumps(output.model_dump(), ensure_ascii=False)
    for token in re.findall(r'(?<!\w)[+−-]?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?', text):
        value = Decimal(re.sub(r'[ \u00a0\u202f]', '', token).replace(',', '.').replace('−', '-'))
        if value not in allowed: raise ValueError('В объяснении есть число, которого нет в исходных данных')
    if any(f.key not in {f['key'] for f in facts.get('factors', [])} for f in output.factors):
        raise ValueError('Неизвестный фактор объяснения')
    if any(a.kind not in {'restock', 'price', 'ads', 'reviews', 'task'} for a in output.actions):
        raise ValueError('Неизвестное действие объяснения')


def prompt(facts):
    rounded = sorted(str(v) for v in allowed_numbers(facts))
    return ('Объясни изменение по числам на русском. Сигналы — сопутствующие факты, не доказанные причины. '
        'Не добавляй чисел. Числа пиши без разделителей тысяч; допустимы перечисленные округления. '
        'Схема: {"summary":str,"factors":[{"key":str,"text":str}],"actions":[{"kind":str,"text":str}]}. '
        'Ключи факторов: price, availability, demand. Действия: restock, price, ads, reviews, task. '
        'Ограничение summary: четыреста символов. Факты:\n'+json.dumps(facts, ensure_ascii=False)+
        '\nДопустимые округления: '+json.dumps(rounded))


def request(db, user, body):
    from . import ai_jobs
    params = insights.parameters(db, user, since=body.since, until=body.until, compare=body.compare,
        provider=body.provider, category=body.category, sku_id=body.sku_id)
    view = insights.read(db, user, **params)
    sku = view['sku']
    facts = dict(delta=sku['delta'], factors=[{'key': f['key'], 'value': f['value']} for f in sku['factors']],
        metrics={k: {c: v[c] for c in ('current', 'previous', 'delta', 'delta_pct')} for k, v in sku['metrics'].items()},
        signals=[dict(key=s['key'], values=s['values']) for s in sku['signals']], complete=sku['complete'])
    subject = sha256(json.dumps([user['tenant_id'], user['id'], params, facts], sort_keys=True).encode()).hexdigest()
    if db.scalar(select(Audit.id).where(Audit.tenant_id == user['tenant_id'], Audit.actor == user['id'],
            Audit.action == 'insights.explain_context', Audit.detail['subject'].as_string() == subject)) is None:
        log(db, user, 'insights.explain_context', dict(subject=subject, params=params, facts=facts, monetary=view['monetary']))
        db.flush()
    job = ai_jobs.enqueue(db, user, 'change_explain', subject, 'insights:'+ai_jobs.user_key(user['id'])+':'+str(body.request_key))
    log(db, user, 'insights.explain_requested', {'job_id': job.id, 'subject': subject, 'params': params})
    db.commit()
    return ai_jobs.present(job)


def status(db, user, job_id):
    from . import ai_jobs
    job = ai_jobs.visible(db, user, job_id)
    if job.task_code != 'change_explain': raise HTTPException(404, 'Объяснение не найдено')
    source(db, user, job.subject_id)
    return ai_jobs.present(job)


def history(db, user, **kwargs):
    params = insights.parameters(db, user, **kwargs)
    events = list(db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.actor == user['id'],
        Audit.action == 'insights.explain_requested').order_by(Audit.created_at.desc()).limit(200)))
    ids = [e.detail['job_id'] for e in events if e.detail['params'] == params][:20]
    jobs = list(db.scalars(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.id.in_(ids),
        AIJob.requested_by == user['id']).order_by(AIJob.created_at.desc())))
    return {'items': [status(db, user, j.id) for j in jobs]}
