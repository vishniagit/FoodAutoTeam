import {useState} from 'react';
import {fireEvent,render,screen} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import {SeasonProfileControls,emptySeasonProfile,seasonRequest,type SeasonProfileDraft} from '../components/SeasonProfileControls';
import {SeasonalForecastReport,type SeasonalForecastOutput} from '../components/SeasonalForecastReport';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
function manual(changes:Partial<SeasonProfileDraft>={}):SeasonProfileDraft{return {...emptySeasonProfile(),mode:'seasonal',manual:true,factors:Array.from({length:12},()=> '1.0000'),source:'Manual supplier season study',version:'3',effectiveFrom:'2025-01-01',effectiveUntil:'2027-12-31',...changes};}
const output:SeasonalForecastOutput={algorithm_version:'seasonal-calendar56-v1',as_of:'2026-01-01',state:'estimated',reason:'stocked_calendar_training_coverage',reliable:true,baseline_deseasonalized_daily:'2.123456',weeks:['14.000000','14.000000','14.000000','14.000000','17.000000','21.000000','21.000000','21.000000','22.000000','28.000000','28.000000','28.000000'],profile:{state:'estimated',reason:'one_year_estimate',source:'prior_complete_calendar_year',source_years:[2025],coverage_year:2025,monthly_covered_dates:Array.from({length:12},()=>14),minimum_monthly_covered_dates:14,factors:['1.00000000000000000001',...Array.from({length:11},()=> '1.5')]},training:{from:'2025-11-06',until_exclusive:'2026-01-01',calendar_days:56,observed_stocked_dates:40,recorded_stockout_dates:5,missing_dates:11},excluded_future_or_current_dates:2};
describe('Optional seasonal controls and exact request',()=>{
 it('baseline defaults omit every additive field and do not expose latent manual assumptions',()=>{
  expect(emptySeasonProfile().mode).toBe('baseline');expect(emptySeasonProfile().factors).toEqual(Array(12).fill(''));expect(seasonRequest(emptySeasonProfile())).toEqual({});expect(seasonRequest({...manual(),mode:'baseline'})).toEqual({});
 });
 it('estimated seasonal mode forces one common scalar and declares no invented manual profile',()=>{
  expect(seasonRequest({...emptySeasonProfile(),mode:'seasonal'})).toEqual({forecast_mode:'seasonal',season:'1',manual_monthly_profile:null});
 });
 it('manual request preserves12 exact strings/source/version/period without factor normalization',()=>{
  const draft=manual({factors:['0.1000','5.0000','1.2345',...Array(9).fill('1.0000')],source:'  Manual source  ',version:'2147483647'});expect(seasonRequest(draft)).toEqual({forecast_mode:'seasonal',season:'1',manual_monthly_profile:{factors:draft.factors,source:'Manual source',version:2147483647,effective_from:'2025-01-01',effective_until:'2027-12-31'}});expect(seasonRequest(draft).manual_monthly_profile?.factors).not.toBe(draft.factors);
 });
 it('refuses fractional/scientific/out-of-bound or incomplete coefficients',()=>{
  for(const bad of ['','0','0.0999','5.0001','1.23456','1e0','NaN','Infinity','01.0000','-1','1,5'])expect(()=>seasonRequest(manual({factors:[bad,...Array(11).fill('1')]}))).toThrow();expect(()=>seasonRequest(manual({factors:Array(11).fill('1')}))).toThrow(/12/);
 });
 it('requires real source, strict declared version and valid bounded calendar period',()=>{
  for(const version of ['0','1.5','1e2','true','2147483648',''])expect(()=>seasonRequest(manual({version}))).toThrow();for(const source of ['  ', 'x'.repeat(501)])expect(()=>seasonRequest(manual({source}))).toThrow();for(const dates of [{effectiveFrom:'2025-02-30'},{effectiveUntil:'2024-01-01'},{effectiveFrom:'1999-12-31'},{effectiveUntil:'2101-01-01'},{effectiveFrom:''}])expect(()=>seasonRequest(manual(dates))).toThrow();expect(()=>seasonRequest(manual({effectiveFrom:'2000-02-29',effectiveUntil:'2100-12-31'}))).not.toThrow();
 });
 it('controlled fields request no API and require explicit seasonal/manual selection',()=>{
  function Harness(){const [value,setValue]=useState(emptySeasonProfile);return <SeasonProfileControls value={value} onChange={setValue}/>;}
  render(<Harness/>);expect(screen.queryByLabelText('Январь, коэффициент')).toBeNull();fireEvent.change(screen.getByLabelText('Модель спроса'),{target:{value:'seasonal'}});expect(screen.queryByLabelText('Январь, коэффициент')).toBeNull();fireEvent.click(screen.getByLabelText('Ввести ручной месячный профиль'));expect(screen.getAllByLabelText(/, коэффициент/)).toHaveLength(12);expect((screen.getByLabelText('Январь, коэффициент') as HTMLInputElement).value).toBe('');fireEvent.change(screen.getByLabelText('Январь, коэффициент'),{target:{value:'1.2345'}});expect((screen.getByLabelText('Январь, коэффициент') as HTMLInputElement).value).toBe('1.2345');expect(api).not.toHaveBeenCalled();
 });
 it('disabled presentation preserves declared inputs and cannot imply verified business data',()=>{
  render(<SeasonProfileControls value={manual()} disabled onChange={vi.fn()}/>);expect((screen.getByLabelText('Источник ручного профиля').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);expect(screen.getByText(/версия не является номером записи БД/)).toBeTruthy();expect(screen.getByText(/Покрытие наблюдений не гарантирует точность/)).toBeTruthy();
 });
});
describe('Read-only seasonal evidence',()=>{
 it('shows exact varied weeks and month coverage rather than an invented flat forecast',()=>{
  render(<SeasonalForecastReport forecast={output}/>);expect(screen.getByText('1.00000000000000000001')).toBeTruthy();expect(screen.getAllByText('21.000000 шт.')).toHaveLength(3);expect(screen.getByText('17.000000 шт.')).toBeTruthy();expect(screen.getAllByRole('row')).toHaveLength(13);expect(screen.getByText(/отсутствующие даты: 11/)).toBeTruthy();expect(screen.getByText(/не измеренную точность/)).toBeTruthy();expect(api).not.toHaveBeenCalled();
 });
 it('explains fallback and missing monthly values explicitly without zero replacement',()=>{
  render(<SeasonalForecastReport forecast={{...output,profile:{...output.profile,state:'fallback',reason:'prior_year_month_coverage_incomplete',monthly_covered_dates:[],source_years:[]}}}/>);expect(screen.getByText(/Нет минимального покрытия каждого месяца/)).toBeTruthy();expect(screen.getAllByText('Нет данных')).toHaveLength(12);expect(screen.getByText(/Исторические годы профиля: не применены/)).toBeTruthy();
 });
 it('manual profile provenance is plain text and backtest excludes manual assumptions',()=>{
  render(<SeasonalForecastReport manualDaily forecast={{...output,profile:{...output.profile,state:'manual',reason:'explicit_manual_profile',manual_source:'<img src=x onerror=alert(1)>',manual_version:3,effective_from:'2025-01-01',effective_until:'2027-12-31'}}}/>);expect(screen.getByText(/<img src=x onerror=alert\(1\)>/)).toBeTruthy();expect(screen.queryByRole('img')).toBeNull();expect(screen.getByText(/Итоговые недели ручного сценария постоянны/)).toBeTruthy();expect(screen.getByText(/MAE\/MAPE не оценивают точность этих предположений/)).toBeTruthy();
 });
 it('labels truncated and incompletely observed sources without verified cabinet claim',()=>{
  render(<SeasonalForecastReport forecast={output} source={{as_of:'2026-01-01',business_timezone:'Europe/Moscow',cutoff:'strictly_before_business_date',raw_rows:1101,truncated:true,registered_labels_count:2,coverage_all_accounts_verified:false,excluded_incomplete_account_dates:3}}/>);expect(screen.getByText(/Предел источника превышен/)).toBeTruthy();expect(screen.getByText(/Полнота всех кабинетов и физический запас не сверены/)).toBeTruthy();
 });
});

describe('Distinct stockout and account-coverage counters',()=>{
 it('shows overlapping exclusions separately and never labels incomplete coverage as stockout',()=>{
  render(<SeasonalForecastReport forecast={{...output,training:{...output.training,recorded_stockout_dates:2,censored_training_dates:5,incomplete_account_training_dates:4,censor_overlap_dates:1}}} source={{as_of:'2026-01-01',business_timezone:'Europe/Moscow',cutoff:'strictly_before_business_date',raw_rows_scanned:100,truncated:false,registered_labels_count:2,coverage_all_accounts_verified:false,excluded_incomplete_account_dates:4,recorded_oos_dates:2,incomplete_account_dates:4,censored_dates:5,censor_overlap_dates:1}}/>);
  expect(screen.getByText(/зарегистрированный дефицит: 2; неполное покрытие кабинетов: 4; всего исключено: 5; пересечение причин: 1/)).toBeTruthy();expect(screen.getByText(/Счётчики причин не суммируются/)).toBeTruthy();expect(screen.queryByText(/причины в этом снимке не разделены/)).toBeNull();
 });
 it('legacy report with no reason separation keeps its old count without inventing an actual OOS count',()=>{
  render(<SeasonalForecastReport forecast={output}/>);expect(screen.getByText(/исключённые даты .причины в этом снимке не разделены.: 5/)).toBeTruthy();expect(screen.queryByText(/зарегистрированный дефицит: 5/)).toBeNull();
 });
});
