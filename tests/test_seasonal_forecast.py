from datetime import date,timedelta,datetime
from decimal import Decimal
import json
import pytest
from apps.api.services.seasonal_forecast import Observation,ManualProfile,forecast,backtest,normalize,ALGORITHM


def year(year,days_per_month=None,january=20,other=10):
    day=date(year,1,1);result=[]
    while day.year==year:
        if days_per_month is None or day.day<=days_per_month:result.append(Observation(day,january if day.month==1 else other,1))
        day+=timedelta(days=1)
    return result


def recent(as_of,units=10,days=56):return [Observation(as_of-timedelta(days=i),units,1) for i in range(1,days+1)]


def test_prior_complete_year_profile_deseasonalizes_before_future_months():
    as_of=date(2026,3,1)
    current=[Observation(row.day,row.units,1) for row in year(2026) if row.day<as_of]
    result=forecast(year(2025)+current,as_of)
    assert result['algorithm_version']==ALGORITHM
    assert result['profile']['reason']=='one_year_estimate'
    assert result['profile']['source_years']==[2025]
    assert result['training']['calendar_days']==56 and result['training']['observed_stocked_dates']==56
    assert all(week=='70.000000' for week in result['weeks'])
    assert result['baseline_deseasonalized_daily']=='10.833333'
    assert result['limitations']['accuracy_guaranteed'] is False
    assert result['limitations']['coverage_all_accounts_verified'] is False
    json.dumps(result,allow_nan=False)


def test_future_forecast_switches_months_and_weekly_sums_equal_displayed_daily():
    as_of=date(2026,12,15)
    result=forecast(year(2025)+recent(as_of),as_of)
    assert len(result['weeks'])==12 and len(result['daily_forecast'])==84
    for day in result['daily_forecast']:
        assert day['units']==('20.000000' if date.fromisoformat(day['day']).month==1 else '10.000000')
    for i,week in enumerate(result['weeks']):assert Decimal(week)==sum(Decimal(row['units']) for row in result['daily_forecast'][7*i:7*i+7])


def test_two_consecutive_complete_years_optional_not_required():
    as_of=date(2026,3,1)
    result=forecast(year(2024)+year(2025)+recent(as_of),as_of)
    assert result['profile']['reason']=='two_year_estimate' and result['profile']['source_years']==[2025,2024]
    partial=forecast(year(2024,13)+year(2025,14)+recent(as_of),as_of)
    assert partial['profile']['reason']=='one_year_estimate'
    assert partial['profile']['monthly_covered_dates']==[14]*12


def test_latest_incomplete_year_does_not_cherry_pick_older_complete_year():
    as_of=date(2026,3,1)
    result=forecast(year(2024)+year(2025,13)+recent(as_of),as_of)
    assert result['profile']['reason']=='prior_year_month_coverage_incomplete'
    assert result['profile']['factors']==['1']*12
    assert result['weeks']==['70.000000']*12


@pytest.mark.parametrize('january,other,reason',[(0,0,'all_monthly_demand_zero'),(0,10,'monthly_factor_outside_supported_bounds'),(100000,1,'monthly_factor_outside_supported_bounds')])
def test_zero_or_extreme_profile_falls_back_without_clamping(january,other,reason):
    as_of=date(2026,3,1)
    result=forecast(year(2025,14,january,other)+recent(as_of),as_of)
    assert result['profile']['reason']==reason and result['profile']['factors']==['1']*12


def test_calendar_56_day_window_weights_gaps_not_last_56_records():
    as_of=date(2026,3,1)
    rows=[Observation(as_of-timedelta(days=15-i),i,1) for i in range(1,15)]
    rows.append(Observation(as_of-timedelta(days=57),1000000,1))
    result=forecast(rows,as_of)
    expected=sum(Decimal(i)*(42+i) for i in range(1,15))/sum(range(43,57))
    assert Decimal(result['baseline_deseasonalized_daily'])==expected.quantize(Decimal('.000001'))
    assert result['training']['missing_dates']==42 and result['training']['observed_stocked_dates']==14
    assert result['reliable']


def test_oos_is_censored_not_zero_and_missing_date_is_not_observation():
    as_of=date(2026,3,1)
    rows=recent(as_of,days=14)+[Observation(as_of-timedelta(days=20),999999,0)]
    result=forecast(rows,as_of)
    assert result['daily']=='10.000000'
    assert result['training']['recorded_stockout_dates']==1
    assert result['training']['missing_dates']==41
    assert result['training']['observed_stocked_dates']==14
    empty=forecast([],as_of)
    assert empty['state']=='insufficient_data' and empty['reason']=='no_stocked_training_observations'
    assert not empty['reliable']


def test_future_and_current_observations_excluded_and_permutation_stable():
    as_of=date(2026,3,1)
    rows=year(2025)+recent(as_of)
    baseline=forecast(rows,as_of)
    altered=forecast(list(reversed(rows))+[Observation(as_of,9999999,1),Observation(as_of+timedelta(days=1),9999999,1)],as_of)
    assert altered['weeks']==baseline['weeks'] and altered['profile']==baseline['profile']
    assert altered['excluded_future_or_current_dates']==2
    assert normalize(reversed(rows))==normalize(rows)


@pytest.mark.parametrize('row',[Observation(date(2026,1,1),True,1),Observation(date(2026,1,1),-1,1),Observation(date(2026,1,1),10000001,1),Observation(date(2026,1,1),Decimal('1'),1),Observation(date(2026,1,1),1,True),Observation(datetime(2026,1,1),1,1)])
def test_strict_observation_values(row):
    with pytest.raises(ValueError):forecast([row],date(2026,3,1))


def test_duplicate_and_source_bound_fail_before_computation():
    row=Observation(date(2026,1,1),1,1)
    with pytest.raises(ValueError,match='Duplicate'):forecast([row,row],date(2026,3,1))
    rows=[Observation(date(2020,1,1)+timedelta(days=i),1,1) for i in range(1101)]
    with pytest.raises(ValueError,match='1100'):forecast(iter(rows),date(2026,3,1))
    with pytest.raises(ValueError):forecast([],date(1999,1,1))


def manual(**values):return ManualProfile(**{'factors':(Decimal('1'),)*12,'source':'Manual seasonal profile','version':1,'effective_from':date(2026,1,1),'effective_until':date(2026,12,31),**values})


def test_manual_exact_profile_period_source_version_and_no_backtest_retroactivity():
    as_of=date(2026,3,1)
    profile=manual(factors=(Decimal('2'),)*12)
    result=forecast(recent(as_of),as_of,profile)
    assert result['daily']=='10.000000' and result['profile']['state']=='manual'
    assert result['baseline_deseasonalized_daily']=='5.000000'
    assert result['profile']['manual_version']==1 and result['profile']['verification']=='manual_assumptions_not_externally_verified'
    fallback=forecast(recent(as_of),as_of,manual(effective_from=as_of))
    assert fallback['profile']['reason']=='manual_profile_does_not_cover_training_and_forecast'
    assert 'manual' not in json.dumps(backtest(recent(as_of),as_of)['rows'])


@pytest.mark.parametrize('values',[{'version':True},{'source':'  '},{'factors':(Decimal('1'),)*11},{'factors':(1.0,)*12},{'factors':(Decimal('NaN'),)*12},{'factors':(Decimal('0.00001'),)*12},{'effective_until':date(2025,1,1)}])
def test_invalid_manual_inputs(values):
    with pytest.raises(ValueError):forecast(recent(date(2026,3,1)),date(2026,3,1),manual(**values))


def test_rolling_validation_recomputes_profile_at_each_target_without_future_leak():
    as_of=date(2026,1,8)
    rows=year(2024)+year(2025)+[Observation(date(2026,1,1)+timedelta(days=i),20,1) for i in range(7)]
    result=backtest(rows,as_of)
    before=[row for row in result['rows'] if date.fromisoformat(row['day']).year==2025]
    after=[row for row in result['rows'] if date.fromisoformat(row['day']).year==2026]
    assert all(row['profile_years']==[2024] for row in before)
    assert all(row['profile_years']==[2025,2024] for row in after)
    augmented=rows+[Observation(as_of+timedelta(days=i),9999999,1) for i in range(3)]
    assert backtest(augmented,as_of)==result
    assert result['sample_count']==14 and not result['accuracy_guaranteed']


def test_zero_actual_mape_is_undefined_not_false_accuracy():
    result=backtest(recent(date(2026,3,1),units=0),date(2026,3,1))
    assert result['available'] and result['sample_count']==14 and result['mape_sample_count']==0
    assert result['mape_pct'] is None and result['mape_missing_reason']=='zero_actual_demand'
    assert result['mae']=='0.000000'
    with pytest.raises(ValueError):backtest([],date(2026,3,1),True)
