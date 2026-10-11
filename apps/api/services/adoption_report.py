"""Pure monthly self-report/measurement summary; not causal or financial proof."""
from calendar import monthrange
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from hashlib import sha256
import json
import re
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ALGORITHM = 'monthly-adoption-evidence-v1'
MAX_RECORDS = 1000
MAX_BYTES = 2*1024*1024
ROLES = frozenset(('head','product_manager','analyst','buyer','logistician','designer','marketplace_manager','finance','admin','viewer'))
MEASURED_BASIS = 'completed_task_active_minutes'


@dataclass(frozen=True)
class SurveyEvidence:
    id: str
    actor_ref: str
    role: str
    business_month: date
    revision: int
    previous_hash: str | None
    reported_at: datetime
    used_platform: bool | None
    usefulness: int | None
    subjective_saved_hours: Decimal | None
    source_ref: str
    note: str = ''
    correction_reason: str = ''


@dataclass(frozen=True)
class MeasuredTaskPoint:
    task_ref: str
    role: str
    type_code: str
    business_month: date
    earliest_worked_on: date
    latest_worked_on: date
    actual_minutes: Decimal
    operations_complete: bool
    task_done: bool
    baseline_consistent: bool
    baseline_minutes: Decimal | None
    baseline_period_end: date | None
    baseline_basis: str | None
    source_ref: str
    source_version: int


@dataclass(frozen=True)
class NormativeEstimate:
    id: str
    role: str
    type_code: str
    business_month: date
    operation_count: int
    minutes_per_operation: Decimal
    norm_version: int
    operation_count_basis: str
    source_ref: str


def _json(value): return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)


def _primitive(value):
    if isinstance(value, Decimal): return format(value,'f')
    if isinstance(value,datetime): return value.astimezone(timezone.utc).isoformat()
    if isinstance(value,date): return value.isoformat()
    if isinstance(value,dict): return {key:_primitive(item) for key,item in value.items()}
    if isinstance(value,(tuple,list)): return [_primitive(item) for item in value]
    return value


def _hash(value): return sha256(_json(value).encode('utf-8')).hexdigest()


def _text(value,minimum,maximum):
    if not isinstance(value,str) or not minimum<=len(value)<=maximum or value!=value.strip() or any(ord(char)<32 or ord(char)==127 for char in value): raise ValueError('Invalid bounded source reference')


def _opaque(value,maximum=128):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,'+str(maximum)+'}',value): raise ValueError('Expected opaque identifier or code')


def _role(value):
    if not isinstance(value,str) or value not in ROLES: raise ValueError('Unknown declared role')


def _integer(value,minimum=1,maximum=2147483647):
    if type(value) is not int or not minimum<=value<=maximum: raise ValueError('Expected strict bounded integer')


def _decimal(value,maximum,nullable=False):
    if value is None and nullable:return
    if not isinstance(value,Decimal) or not value.is_finite() or not 0<=value<=maximum or not -2<=value.as_tuple().exponent<=8: raise ValueError('Expected bounded finite exact Decimal with at most2 decimal places')


def _date(value):
    if type(value) is not date or not 2000<=value.year<=2100: raise ValueError('Unsupported business date')


def _month(value):
    _date(value)
    if value.day!=1: raise ValueError('Business month must be its first calendar day')


def _clock(value):
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None or not 2000<=value.year<=2101: raise ValueError('Expected aware observation instant')


def _context(month,zone,instant,expected_roles,scope_source):
    _month(month);_clock(instant)
    if not isinstance(zone,str) or len(zone)>100: raise ValueError('Invalid business timezone')
    try:local=instant.astimezone(ZoneInfo(zone)).date()
    except ZoneInfoNotFoundError:raise ValueError('Unknown business timezone') from None
    end=date(month.year+int(month.month==12),1 if month.month==12 else month.month+1,1)
    if local<end: raise ValueError('Business month is not closed in the declared timezone')
    if type(expected_roles) is not tuple or any(not isinstance(role,str) for role in expected_roles) or len(set(expected_roles))!=len(expected_roles): raise ValueError('Expected unique immutable declared role scope')
    for role in expected_roles:_role(role)
    if expected_roles:_text(scope_source,3,500)
    elif scope_source is not None:raise ValueError('Role scope source requires explicit roles')


def validate_survey(row,month,instant,zone='UTC'):
    if not isinstance(row,SurveyEvidence):raise ValueError('Expected immutable survey evidence')
    _opaque(row.id);_opaque(row.actor_ref);_role(row.role);_month(row.business_month);_integer(row.revision)
    if row.business_month!=month:raise ValueError('Evidence business month differs')
    _clock(row.reported_at)
    if row.reported_at>instant:raise ValueError('Future survey observation')
    closed_on=date(month.year+int(month.month==12),1 if month.month==12 else month.month+1,1)
    if row.reported_at.astimezone(ZoneInfo(zone)).date()<closed_on:raise ValueError('Survey was reported before its business month closed')
    if row.previous_hash is not None and (not isinstance(row.previous_hash,str) or not re.fullmatch(r'[0-9a-f]{64}',row.previous_hash)):raise ValueError('Invalid previous evidence hash')
    if (row.revision==1)!=(row.previous_hash is None):raise ValueError('First revision requires no previous hash')
    if row.used_platform is not None and type(row.used_platform) is not bool:raise ValueError('Expected explicit nullable usage answer')
    if row.usefulness is not None:_integer(row.usefulness,1,5)
    _decimal(row.subjective_saved_hours,Decimal(monthrange(month.year,month.month)[1]*24),True)
    _text(row.source_ref,3,500)
    if not isinstance(row.note,str) or len(row.note)>4000 or '\x00' in row.note:raise ValueError('Invalid bounded private note')
    if row.revision>1:_text(row.correction_reason,3,1000)
    elif row.correction_reason!='':raise ValueError('First evidence is not a correction')


def evidence_hash(row): return _hash(_primitive(asdict(row)))


def _validate_measurement(row,month):
    if not isinstance(row,MeasuredTaskPoint):raise ValueError('Expected measured task point')
    _opaque(row.task_ref);_role(row.role);_opaque(row.type_code,80);_month(row.business_month)
    _date(row.earliest_worked_on);_date(row.latest_worked_on)
    if row.business_month!=month or row.earliest_worked_on.replace(day=1)!=month or row.latest_worked_on.replace(day=1)!=month or row.latest_worked_on<row.earliest_worked_on:raise ValueError('Measurement window is outside business month')
    _decimal(row.actual_minutes,Decimal('100000000'))
    _decimal(row.baseline_minutes,Decimal('100000'),True)
    if row.baseline_period_end is not None:_date(row.baseline_period_end)
    for flag in (row.operations_complete,row.task_done,row.baseline_consistent):
        if type(flag) is not bool:raise ValueError('Expected explicit measurement completeness flag')
    if row.baseline_basis is not None:_text(row.baseline_basis,1,100)
    _text(row.source_ref,3,500);_integer(row.source_version)


def _validate_norm(row,month):
    if not isinstance(row,NormativeEstimate):raise ValueError('Expected declared normative estimate')
    _opaque(row.id);_role(row.role);_opaque(row.type_code,80);_month(row.business_month)
    if row.business_month!=month:raise ValueError('Normative window is outside business month')
    _integer(row.operation_count,0,10000000);_decimal(row.minutes_per_operation,Decimal('100000'));_integer(row.norm_version)
    if row.operation_count_basis not in ('manually_declared','immutable_operation_evidence'):raise ValueError('Unsupported operation count provenance')
    _text(row.source_ref,3,500)


def _collect(month,zone,instant,surveys,measurements,norms,expected_roles,scope_source,source_complete):
    _context(month,zone,instant,expected_roles,scope_source)
    if type(source_complete) is not bool:raise ValueError('Expected source completeness declaration')
    payload={'algorithm_version':ALGORITHM,'business_month':month.isoformat(),'timezone':zone,
        'expected_roles':sorted(expected_roles),'role_scope_source':scope_source,'surveys':[],'measurements':[],'norms':[],
        'source_complete':source_complete,'blocker':None if source_complete else 'caller_declared_incomplete_source'}
    def unknown(code):
        return {**payload,'surveys':[],'measurements':[],'norms':[],'source_complete':False,'blocker':code}
    if not source_complete:return payload
    count=0;size=len(_json(payload).encode('utf-8'))
    for kind,records,validator in [('surveys',surveys,lambda row:validate_survey(row,month,instant,zone)),
        ('measurements',measurements,lambda row:_validate_measurement(row,month)),('norms',norms,lambda row:_validate_norm(row,month))]:
        for row in records:
            count+=1
            if count>MAX_RECORDS:return unknown('source_record_limit_exceeded')
            validator(row);item=_primitive(asdict(row));size+=len(_json(item).encode('utf-8'))+1
            if size>MAX_BYTES-65536:return unknown('source_bytes_limit_exceeded')
            payload[kind].append(item)
    payload['surveys'].sort(key=lambda row:(row['actor_ref'],row['role'],row['revision'],row['id']))
    payload['measurements'].sort(key=lambda row:row['task_ref'])
    payload['norms'].sort(key=lambda row:row['id'])
    return payload


def _compute(payload):
    role_codes=set(payload['expected_roles'])|{row['role'] for kind in ('surveys','measurements','norms') for row in payload[kind]}
    result={'algorithm_version':ALGORITHM,'business_month':payload['business_month'],'timezone':payload['timezone'],
        'source_hash':_hash(payload),'state':'available' if payload['source_complete'] else 'insufficient_data','blocker':payload['blocker'],
        'role_scope':'explicit_declared_plus_observed_roles' if payload['expected_roles'] else 'observed_roles_only',
        'roles':[],'company_saved_hours':None,'financial_effect_rub':None,'business_metrics':None,
        'external_or_company_verified':False,'limitations':['self_report_subjective','normative_estimate_not_measured_savings',
            'baseline_difference_not_causal_effect','no_employee_census_or_response_rate','business_metrics_not_supplied']}
    if not payload['source_complete']:
        result['roles']=[{'role':role,'state':'unknown','respondents':None,'measured_minutes':None,'normative_estimated_minutes':None} for role in sorted(role_codes)]
        return result
    ids=set();groups={}
    for row in payload['surveys']:
        if row['id'] in ids:raise ValueError('Duplicate evidence identity')
        ids.add(row['id']);groups.setdefault((row['actor_ref'],row['role']),[]).append(row)
    latest=[]
    for chain in groups.values():
        previous=None
        for sequence,row in enumerate(sorted(chain,key=lambda row:row['revision']),1):
            if row['revision']!=sequence or row['previous_hash']!=(_hash(previous) if previous else None):raise ValueError('Ambiguous, incomplete or forked survey revision chain')
            if previous and row['reported_at']<previous['reported_at']:raise ValueError('Correction observation precedes earlier evidence')
            previous=row
        latest.append(previous)
    task_ids=set();norm_ids=set();norm_keys=set()
    for row in payload['measurements']:
        if row['task_ref'] in task_ids:raise ValueError('Task measurement must not be double counted')
        task_ids.add(row['task_ref'])
    for row in payload['norms']:
        key=(row['role'],row['type_code'])
        if row['id'] in norm_ids or key in norm_keys:raise ValueError('Ambiguous repeated normative estimate')
        norm_ids.add(row['id']);norm_keys.add(key)
    with localcontext() as context:
        context.prec=80
        for role in sorted(role_codes):
            respondents=[row for row in latest if row['role']==role]
            usage=[row['used_platform'] for row in respondents if row['used_platform'] is not None]
            ratings=[row['usefulness'] for row in respondents if row['usefulness'] is not None]
            declared=[Decimal(row['subjective_saved_hours']) for row in respondents if row['subjective_saved_hours'] is not None]
            facts=[row for row in payload['measurements'] if row['role']==role]
            comparable=[row for row in facts if row['operations_complete'] and row['task_done'] and row['baseline_consistent'] and
                row['baseline_minutes'] is not None and row['baseline_period_end'] is not None and row['baseline_basis']==MEASURED_BASIS and row['baseline_period_end']<row['earliest_worked_on']]
            estimates=[row for row in payload['norms'] if row['role']==role]
            actual=sum((Decimal(row['actual_minutes']) for row in facts),Decimal(0)) if facts else None
            baseline=sum((Decimal(row['baseline_minutes']) for row in comparable),Decimal(0)) if comparable else None
            comparable_actual=sum((Decimal(row['actual_minutes']) for row in comparable),Decimal(0)) if comparable else None
            estimated=sum((row['operation_count']*Decimal(row['minutes_per_operation']) for row in estimates),Decimal(0)) if estimates else None
            result['roles'].append({'role':role,'state':'observed' if respondents or facts or estimates else 'no_response_or_measurement',
                'respondents':len(respondents),'survey_revisions':sum(len(chain) for key,chain in groups.items() if key[1]==role),
                'usage_known_answers':len(usage),'usage_unknown_answers':len(respondents)-len(usage),'reported_users':sum(usage),
                'usage_pct_of_known_answers':format((Decimal(sum(usage))*100/len(usage)).quantize(Decimal('0.01')),'f') if usage else None,
                'usefulness_known_answers':len(ratings),'mean_usefulness':format((Decimal(sum(ratings))/len(ratings)).quantize(Decimal('0.01')),'f') if ratings else None,
                'subjective_hours_known_answers':len(declared),'sum_declared_subjective_hours':format(sum(declared),'.2f') if declared else None,
                'subjective_hours_basis':'sum_of_declared_estimates_not_team_saved_hours','response_rate_of_employees':None,
                'measured_tasks':len(facts),'measured_minutes':format(actual,'.2f') if actual is not None else None,
                'comparable_tasks':len(comparable),'comparable_baseline_minutes':format(baseline,'.2f') if baseline is not None else None,
                'comparable_actual_minutes':format(comparable_actual,'.2f') if comparable_actual is not None else None,
                'baseline_difference_minutes':format(baseline-comparable_actual,'.2f') if baseline is not None else None,
                'measured_basis':MEASURED_BASIS,'normative_estimated_minutes':format(estimated,'.2f') if estimated is not None else None,
                'normative_basis':'declared_operation_count_times_current_norm_not_actual_effort'})
    return result


def freeze(month:date,zone:str,instant:datetime,*,surveys:Iterable[SurveyEvidence]=(),measurements:Iterable[MeasuredTaskPoint]=(),
           norms:Iterable[NormativeEstimate]=(),expected_roles:tuple[str,...]=(),role_scope_source:str|None=None,source_complete=True):
    payload=_collect(month,zone,instant,surveys,measurements,norms,expected_roles,role_scope_source,source_complete)
    snapshot={'inputs':payload,'validation_as_of_utc':instant.astimezone(timezone.utc).isoformat(),'result':_compute(payload)}
    if len(_json(snapshot).encode('utf-8'))>MAX_BYTES:raise ValueError('Frozen monthly evidence exceeds2MiB')
    return snapshot


def report(*args,**kwargs):return freeze(*args,**kwargs)['result']


def replay(snapshot):
    if len(_json(snapshot).encode('utf-8'))>MAX_BYTES:raise ValueError('Frozen monthly evidence exceeds2MiB')
    payload=snapshot['inputs']
    if payload['algorithm_version']!=ALGORITHM:raise ValueError('Unsupported monthly report version')
    if sum(len(payload[kind]) for kind in ('surveys','measurements','norms'))>MAX_RECORDS:raise ValueError('Frozen monthly evidence exceeds record limit')
    month=date.fromisoformat(payload['business_month']);instant=datetime.fromisoformat(snapshot['validation_as_of_utc'])
    surveys=[SurveyEvidence(**{**row,'business_month':date.fromisoformat(row['business_month']),
        'reported_at':datetime.fromisoformat(row['reported_at']),'subjective_saved_hours':Decimal(row['subjective_saved_hours']) if row['subjective_saved_hours'] is not None else None}) for row in payload['surveys']]
    measurements=[MeasuredTaskPoint(**{**row,'business_month':date.fromisoformat(row['business_month']),
        'earliest_worked_on':date.fromisoformat(row['earliest_worked_on']),'latest_worked_on':date.fromisoformat(row['latest_worked_on']),
        'actual_minutes':Decimal(row['actual_minutes']),'baseline_minutes':Decimal(row['baseline_minutes']) if row['baseline_minutes'] is not None else None,
        'baseline_period_end':date.fromisoformat(row['baseline_period_end']) if row['baseline_period_end'] is not None else None}) for row in payload['measurements']]
    norms=[NormativeEstimate(**{**row,'business_month':date.fromisoformat(row['business_month']),
        'minutes_per_operation':Decimal(row['minutes_per_operation'])}) for row in payload['norms']]
    rebuilt=freeze(month,payload['timezone'],instant,surveys=surveys,measurements=measurements,norms=norms,
        expected_roles=tuple(payload['expected_roles']),role_scope_source=payload['role_scope_source'],source_complete=payload['source_complete'])
    if not payload['source_complete']:
        allowed={'caller_declared_incomplete_source','source_record_limit_exceeded','source_bytes_limit_exceeded'}
        if payload['blocker'] not in allowed:raise ValueError('Unknown incomplete source reason')
        rebuilt['inputs']['blocker']=payload['blocker'];rebuilt['result']=_compute(rebuilt['inputs'])
    return {'matches':rebuilt['result']==snapshot['result'] and rebuilt['inputs']==payload,'result':rebuilt['result'],
        'basis':'frozen_monthly_evidence_no_current_database_or_company_verification'}
