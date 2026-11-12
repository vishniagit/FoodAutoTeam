import {helpMoney,type HelpReference,type HelpContext} from '../../lib/contextHelp';
import type {FinanceOverview} from './Finance';
import type {WbOverview} from './wbFinance';
import type {OpexReport} from './opex';

const financeIds={revenue:'finance-finance.b702d6de',fees:'finance-finance.fe7f0e50',payout:'finance-finance.ba594dc9',cogs:'finance-finance.24993fca',profit:'finance-finance.0f20fe39',opex:'finance.opex',afterOpex:'finance.after-opex'} as const;
/** Format only server-supplied operands and results; do not repeat accounting math here. */
export function financeMetricHelp(data:FinanceOverview,metric:keyof typeof financeIds):HelpReference{
 const t=data.total;
 const context:HelpContext={since:data.since,until:data.until,unit:'money',rounding:true,complete:t.complete,
  source:data.providers.map(p=>p.name+' — '+p.source+(p.complete?'':' (неполный период)')).join('; '),warnings:data.gaps.map(g=>g.title)};
 const values={revenue:t.revenue,fees:t.fees,payout:t.payout,cogs:t.cogs,profit:t.profit,opex:t.opex,afterOpex:t.profit_after_opex};
 context.value=values[metric];
 if(metric==='payout')context.calculation=helpMoney(t.revenue)+' выручки + ('+helpMoney(t.fees)+') изменений начисления = '+helpMoney(t.payout)+'.';
 if(metric==='profit'&&t.profit!=null)context.calculation=helpMoney(t.payout)+' к выплате − '+helpMoney(t.cogs)+' себестоимости = '+helpMoney(t.profit)+'.';
 if(metric==='profit'&&t.profit==null){context.value=t.profit_known;context.complete=false;context.warnings=[...context.warnings??[],'Частичная прибыль только по товарам с известной себестоимостью; покрытие выручки: '+t.cost_coverage+' %.'];}
 if(metric==='opex'||metric==='afterOpex'){
  context.warnings=[...context.warnings??[],
   'Источник рекламы: '+(t.ads_source==='bank'?'банковская выписка':t.ads_source==='marketplace'?'отчёты площадок':t.ads_source==='both'?'отчёты площадок и выписка':t.ads_source==='unresolved'?'не выбран; результат предварительный':t.ads_source??'не указан')+'.',
   ...(t.opex_accrual_since?['Месяцы начисления расходов: '+t.opex_accrual_since+' — '+t.opex_accrual_until+'.']:[]),
   ...(t.accrual_compatible_window===false?['Для сопоставимой прибыли выберите полный календарный месяц.']:[]),
   ...(t.opex==null?['Операционные расходы не внесены; это не нулевые расходы.']:[])];
  if(metric==='afterOpex'&&t.ads_adjustment!=null&&(t.profit_after_opex??t.profit_after_opex_known)!=null){
   const partial=t.profit_after_opex==null;
   context.value=t.profit_after_opex??t.profit_after_opex_known;
   context.calculation=helpMoney(partial?t.profit_known:t.profit)+(partial?' известной части валовой прибыли':' валовой прибыли')+' + '+helpMoney(t.ads_adjustment)+' корректировки рекламы − '+helpMoney(t.opex)+' расходов = '+helpMoney(context.value)+'.';
   if(partial){context.complete=false;context.warnings=[...context.warnings??[],'Неполная прибыль: товары без себестоимости исключены, все общие расходы вычтены.'];}
  }
 }
 return {id:financeIds[metric],context};
}
const wbIds={revenue:'finance-wb-finance.209b8be0',deductions:'finance-wb-finance.904c3dd0',payout:'finance-wb-finance.8a7c91a3',profit:'finance-wb-finance.0f20fe39'} as const;
export function wbMetricHelp(data:WbOverview,metric:keyof typeof wbIds):HelpReference{
 const t=data.ready?data.total:null;
 const context:HelpContext={value:t?.[metric],since:data.since,until:data.until,unit:'money',currency:data.currency,provider:'WB',source:data.source.origin==='cabinet'?'Файл финансового отчёта из кабинета':'Финансовые отчёты API',complete:data.ready,warnings:data.quality};
 if(metric==='revenue'&&t)context.calculation=helpMoney(t.sales_amount,data.currency)+' продаж − '+helpMoney(t.returns_amount,data.currency)+' возвратов = '+helpMoney(t.revenue,data.currency)+'.';
 if(metric==='payout'&&t)context.calculation=helpMoney(t.revenue,data.currency)+' выручки − '+helpMoney(t.deductions,data.currency)+' удержаний + '+helpMoney(t.compensation,data.currency)+' компенсаций = '+helpMoney(t.payout,data.currency)+'.';
 if(metric==='profit'&&t){context.calculation=helpMoney(t.payout,data.currency)+' к выплате − '+helpMoney(t.cogs,data.currency)+' себестоимости = '+helpMoney(t.profit,data.currency)+'.';if(!t.cost_complete)context.warnings=[...data.quality,'Не указана себестоимость части товаров.'];}
 return {id:wbIds[metric],context};
}
export function opexMetricHelp(data:OpexReport,metric:'total'|'monthly_average'):HelpReference{
 return {id:metric==='total'?'finance-opex-journal.72634a77':'finance-opex-journal.341f47ec',context:{value:data[metric],unit:'money',since:data.since,until:data.until,source:'Сохранённые записи операционных расходов',...(metric==='monthly_average'?{calculation:helpMoney(data.total)+' / '+data.months+' календарных месяцев = '+helpMoney(data.monthly_average)+'.'}:{})}};
}

import type {CalculationPreview} from './calculations';
import {scenarioMetricIds} from '../../lib/contextHelpFields';
/** Explain the saved server response. Formatting operands does not calculate another result. */
export function scenarioResultHelp(preview:CalculationPreview,index:number):HelpReference{
 const {result:r,inputs:i,kind}=preview,id=scenarioMetricIds[kind][index];
 if(!id)throw new RangeError('Unknown scenario metric');
 const scalar=(key:string)=>typeof i[key]==='string'||typeof i[key]==='number'?i[key] as string|number:undefined;
 const values=kind==='economics'?[r.profit,r.margin_pct,r.break_even_price,r.minimum_price,r.period_after_overhead]:kind==='procurement'?[r.quantity,r.budget_required,r.days_of_stock,r.eligible_inbound,r.demand]:[r.investment,r.monthly_contribution,r.payback_months,r.sell_through_months];
 const context:HelpContext={value:values[index],unit:kind==='economics'&&index===1?'percent':kind==='procurement'&&index!==1||kind==='launch'&&index>=2?'number':'money',source:[typeof i.source_ref==='string'?i.source_ref:undefined,typeof i.as_of==='string'?'Расчёт на '+i.as_of:undefined,preview.cost?'Стоимость v'+preview.cost.version+' с '+preview.cost.effective_on+' / '+preview.cost.unit:undefined].filter(Boolean).join(' · '),provider:typeof i.channel==='string'?i.channel:undefined,complete:r.state==='ready',warnings:[...r.reasons??[],...(preview.cost_is_plan?['Использована плановая стоимость.']:[]),'Итог и слагаемые получены от сервера; округление отдельных строк может влиять на их видимую сумму.']};
 if(kind==='economics'){
  if(index===0&&r.breakdown?.length)context.calculation=r.breakdown.map((row,index)=>(index?'− ':'')+helpMoney(row.amount)+' ('+row.label+')').join(' ')+' = '+helpMoney(r.profit);
  if(index===1&&r.profit!=null&&scalar('price')!=null)context.calculation=helpMoney(r.profit)+' / '+helpMoney(scalar('price'))+' × 100 % = '+(r.margin_pct??'неизвестно')+' %';
  if(index===4&&r.profit!=null&&scalar('units')!=null&&scalar('overhead')!=null)context.calculation=helpMoney(r.profit)+' × '+scalar('units')+' − '+helpMoney(scalar('overhead'))+' = '+helpMoney(r.period_after_overhead);
 }else if(kind==='procurement'){
  if(index===1&&r.quantity!=null&&preview.cost)context.calculation=r.quantity+' × '+helpMoney(preview.cost.unit_cost,'RUB',6)+' = '+helpMoney(r.budget_required);
  if(index===2&&scalar('available')!=null&&scalar('reserved')!=null&&scalar('daily_demand')!=null)context.calculation='('+scalar('available')+' − '+scalar('reserved')+') / '+scalar('daily_demand')+' = '+(r.days_of_stock??'неизвестно')+' дней';
 }else{
  if(index===0&&r.purchase!=null)context.calculation=helpMoney(r.purchase)+' закупки + '+helpMoney(scalar('setup_cost'))+' запуска + '+helpMoney(scalar('freight'))+' логистики + '+helpMoney(scalar('working_capital'))+' оборотного капитала = '+helpMoney(r.investment);
  if(index===1)context.calculation=helpMoney(scalar('contribution_per_unit'))+' × '+(scalar('monthly_units')??'неизвестно')+' = '+helpMoney(r.monthly_contribution);
  if(index===2&&r.investment!=null&&r.monthly_contribution!=null)context.calculation=helpMoney(r.investment)+' / '+helpMoney(r.monthly_contribution)+' = '+(r.payback_months??'не достигается')+' мес.';
  if(index===3&&scalar('batch_units')!=null&&scalar('monthly_units')!=null)context.calculation=scalar('batch_units')+' / '+scalar('monthly_units')+' = '+(r.sell_through_months??'не определяется')+' мес.';
 }
 return {id,context};
}
