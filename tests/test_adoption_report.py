from copy import deepcopy
from dataclasses import replace, FrozenInstanceError
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import pytest
from apps.api.services import adoption_report as service

MONTH=date(2026,4,1)
AT=datetime(2026,5,5,12,tzinfo=timezone.utc)


def survey(**extra):
    row=service.SurveyEvidence('s1','opaque:subject','buyer',MONTH,1,None,AT-timedelta(days=1),True,4,Decimal('1.25'),'Manual survey source','private note')
    return replace(row,**extra)


def measured(**extra):
    row=service.MeasuredTaskPoint('task:one','buyer','supplier_rfq',MONTH,date(2026,4,3),date(2026,4,4),Decimal('75.50'),True,True,True,
        Decimal('60.25'),date(2026,3,31),service.MEASURED_BASIS,'Frozen effort source',2)
    return replace(row,**extra)


def norm(**extra):
    return replace(service.NormativeEstimate('norm:one','buyer','supplier_rfq',MONTH,3,Decimal('12.25'),2,'manually_declared','Manual operation counts'),**extra)


def freeze(**extra):return service.freeze(MONTH,'Europe/Moscow',AT,**extra)


def test_three_bases_separate_negative_comparable_difference_no_causal_claim():
    snapshot=freeze(surveys=[survey()],measurements=[measured()],norms=[norm()])
    row=snapshot['result']['roles'][0]
    assert row['sum_declared_subjective_hours']=='1.25'
    assert row['measured_minutes']=='75.50' and row['comparable_baseline_minutes']=='60.25'
    assert row['baseline_difference_minutes']=='-15.25' and row['normative_estimated_minutes']=='36.75'
    assert snapshot['result']['company_saved_hours'] is snapshot['result']['financial_effect_rub'] is None
    assert row['response_rate_of_employees'] is None
    assert 'opaque:subject' not in json.dumps(snapshot['result']) and 'private note' not in json.dumps(snapshot['result'])
    assert 'Frozen effort source' not in json.dumps(snapshot['result'])


def test_append_correction_latest_revision_exact_hash_chain_and_no_double_count():
    first=survey();second=replace(first,id='s2',revision=2,previous_hash=service.evidence_hash(first),subjective_saved_hours=Decimal('2.50'),
        reported_at=AT,used_platform=False,correction_reason='Corrected recollection')
    result=freeze(surveys=[second,first])['result']['roles'][0]
    assert result['respondents']==1 and result['survey_revisions']==2 and result['sum_declared_subjective_hours']=='2.50'
    assert result['reported_users']==0 and result['usage_pct_of_known_answers']=='0.00'


@pytest.mark.parametrize('broken', ['gap','fork','wrong_hash','duplicate_id','earlier_date'])
def test_ambiguous_incomplete_chains_are_rejected_not_arbitrarily_selected(broken):
    first=survey();second=replace(first,id='s2',revision=2,previous_hash=service.evidence_hash(first),reported_at=AT,correction_reason='Corrected result')
    rows=[first,second]
    if broken=='gap':rows=[first,replace(second,revision=3)]
    if broken=='fork':rows.append(replace(second,id='s3'))
    if broken=='wrong_hash':rows=[first,replace(second,previous_hash='0'*64)]
    if broken=='duplicate_id':rows=[first,replace(second,id=first.id)]
    if broken=='earlier_date':rows=[first,replace(second,reported_at=first.reported_at-timedelta(seconds=1))]
    with pytest.raises(ValueError):freeze(surveys=rows)


def test_missing_answers_unknown_vs_explicit_zero_and_no_invented_missing_role():
    snapshot=freeze(surveys=[survey(used_platform=None,usefulness=None,subjective_saved_hours=None)])
    row=snapshot['result']['roles'][0]
    assert row['usage_unknown_answers']==1 and row['usage_pct_of_known_answers'] is None
    assert row['mean_usefulness'] is row['sum_declared_subjective_hours'] is row['measured_minutes'] is None
    assert [row['role'] for row in snapshot['result']['roles']]==['buyer']
    explicit=freeze(surveys=[survey(subjective_saved_hours=Decimal(0))],expected_roles=('buyer','finance'),role_scope_source='Declared monthly role scope')['result']
    assert explicit['roles'][0]['sum_declared_subjective_hours']=='0.00'
    assert explicit['roles'][1]['role']=='finance' and explicit['roles'][1]['state']=='no_response_or_measurement'
    assert explicit['roles'][1]['measured_minutes'] is None
    assert freeze()['result']['roles']==[]


def test_observed_adoption_percentage_uses_known_answers_not_employee_census():
    result=freeze(surveys=[survey(),survey(id='s2',actor_ref='actor:two',used_platform=False),survey(id='s3',actor_ref='actor:three',used_platform=None)])['result']['roles'][0]
    assert result['respondents']==3 and result['usage_known_answers']==2 and result['usage_unknown_answers']==1
    assert result['usage_pct_of_known_answers']=='50.00' and result['response_rate_of_employees'] is None


@pytest.mark.parametrize('extra',[{'operations_complete':False},{'task_done':False},{'baseline_consistent':False},
    {'baseline_basis':'current_norm_estimate'},{'baseline_period_end':date(2026,4,3)},{'baseline_minutes':None}])
def test_incomparable_effort_never_reported_as_savings(extra):
    row=freeze(measurements=[measured(**extra)])['result']['roles'][0]
    assert row['measured_minutes']=='75.50' and row['comparable_tasks']==0
    assert row['baseline_difference_minutes'] is row['comparable_baseline_minutes'] is None


def test_duplicate_task_or_normative_type_basis_rejected():
    with pytest.raises(ValueError):freeze(measurements=[measured(),measured()])
    with pytest.raises(ValueError):freeze(norms=[norm(),norm(id='other')])
    with pytest.raises(ValueError):freeze(norms=[norm(operation_count_basis='task_updated_at_month')])


def test_month_closure_in_business_timezone_not_utc_date_and_observation_cutoff():
    edge=datetime(2026,4,30,22,tzinfo=timezone.utc)
    with pytest.raises(ValueError):service.freeze(MONTH,'UTC',edge)
    assert service.freeze(MONTH,'Europe/Moscow',edge)['result']['business_month']=='2026-04-01'
    assert service.freeze(MONTH,'Europe/Moscow',edge,surveys=[survey(reported_at=edge)])['result']['roles'][0]['respondents']==1
    with pytest.raises(ValueError):freeze(surveys=[survey(reported_at=AT+timedelta(seconds=1))])
    with pytest.raises(ValueError):freeze(surveys=[survey(reported_at=datetime(2026,4,29,tzinfo=timezone.utc))])
    with pytest.raises(ValueError):service.freeze(date(2026,4,2),'Europe/Moscow',AT)
    with pytest.raises(ValueError):service.freeze(MONTH,'no/timezone',AT)


def test_report_sourcehash_stable_across_capture_clock_and_sorted_input_replay():
    first=survey();other=survey(id='s2',actor_ref='actor:two')
    a=freeze(surveys=[other,first],measurements=[measured()],norms=[norm()])
    b=service.freeze(MONTH,'Europe/Moscow',AT+timedelta(days=1),surveys=[first,other],measurements=[measured()],norms=[norm()])
    assert a['result']==b['result'] and a['inputs']==b['inputs']
    assert service.replay(json.loads(json.dumps(a)))['matches']
    altered=deepcopy(a);altered['inputs']['surveys'][0]['subjective_saved_hours']='9.25'
    assert not service.replay(altered)['matches']
    with pytest.raises(FrozenInstanceError):first.role='finance'


def test_bounded_record_iteration_incomplete_output_unknown_not_partial_numbers():
    seen=[]
    def rows():
        for i in range(service.MAX_RECORDS+100):
            seen.append(i);yield survey(id=f's{i}',actor_ref=f'actor:{i}')
    snapshot=freeze(surveys=rows(),expected_roles=('buyer',),role_scope_source='Declared role scope')
    assert len(seen)==service.MAX_RECORDS+1
    assert snapshot['result']['state']=='insufficient_data' and snapshot['result']['blocker']=='source_record_limit_exceeded'
    assert snapshot['result']['roles'][0]['respondents'] is snapshot['result']['roles'][0]['measured_minutes'] is None
    assert snapshot['inputs']['surveys']==[] and service.replay(snapshot)['matches']


def test_utf8_source_byte_cap_and_caller_incomplete_fail_closed():
    rows=[survey(id=f's{i}',actor_ref=f'actor:{i}',note='я'*4000) for i in range(400)]
    snapshot=freeze(surveys=rows)
    assert snapshot['result']['blocker']=='source_bytes_limit_exceeded' and snapshot['result']['roles']==[]
    assert service.replay(snapshot)['matches']
    incomplete=freeze(surveys=[survey()],source_complete=False)
    assert incomplete['result']['blocker']=='caller_declared_incomplete_source' and not incomplete['inputs']['surveys']
    assert service.replay(incomplete)['matches']


@pytest.mark.parametrize('extra',[{'subjective_saved_hours':True},{'subjective_saved_hours':1.5},
    {'subjective_saved_hours':Decimal('NaN')},{'subjective_saved_hours':Decimal('0.001')},{'subjective_saved_hours':Decimal('0E+999999999')},
    {'subjective_saved_hours':Decimal(721)},{'revision':True},{'usefulness':False},{'used_platform':1},
    {'actor_ref':'Person Name'},{'role':'invented'},{'note':'x'*4001},{'source_ref':'x'*501}])
def test_strict_survey_numeric_identifier_and_bounds(extra):
    with pytest.raises(ValueError):freeze(surveys=[survey(**extra)])


@pytest.mark.parametrize('kind,extra',[('measurement',{'actual_minutes':1.5}),('measurement',{'source_version':True}),
    ('measurement',{'earliest_worked_on':date(2026,3,31)}),('norm',{'operation_count':True}),
    ('norm',{'minutes_per_operation':Decimal('Infinity')}),('norm',{'norm_version':1.5})])
def test_strict_measured_and_normative_inputs(kind,extra):
    with pytest.raises(ValueError):freeze(**({'measurements':[measured(**extra)]} if kind=='measurement' else {'norms':[norm(**extra)]}))


def test_declared_role_scope_requires_source_no_default_company_roles():
    with pytest.raises(ValueError):freeze(expected_roles=('buyer',))
    with pytest.raises(ValueError):freeze(expected_roles=('buyer','buyer'),role_scope_source='Declared scope')
    with pytest.raises(ValueError):freeze(expected_roles=('invented',),role_scope_source='Declared scope')
    with pytest.raises(ValueError):freeze(source_complete=1)


def test_exact_large_current_norm_estimate_zero_is_explicit_not_invented_actual():
    row=freeze(norms=[norm(operation_count=10000000,minutes_per_operation=Decimal('100000'))])['result']['roles'][0]
    assert row['normative_estimated_minutes']=='1000000000000.00'
    assert row['measured_minutes'] is row['baseline_difference_minutes'] is None
    assert freeze(norms=[norm(operation_count=0)])['result']['roles'][0]['normative_estimated_minutes']=='0.00'


def test_replay_rejects_oversized_or_excessive_snapshot_before_reconstruction():
    snapshot=freeze(surveys=[survey()])
    excessive=deepcopy(snapshot);excessive['inputs']['surveys']*=service.MAX_RECORDS+1
    with pytest.raises(ValueError,match='record limit'):service.replay(excessive)
    oversized=deepcopy(snapshot);oversized['inputs']['surveys'][0]['note']='x'*service.MAX_BYTES
    with pytest.raises(ValueError,match='2MiB'):service.replay(oversized)
