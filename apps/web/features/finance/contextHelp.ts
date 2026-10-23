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
 if(metric==='profit')context.calculation=helpMoney(t.payout)+' к выплате − '+helpMoney(t.cogs)+' себестоимости = '+helpMoney(t.profit)+'.';
 if(metric==='opex'||metric==='afterOpex'){
  context.warnings=[...context.warnings??[],
   'Источник рекламы: '+(t.ads_source==='bank'?'банковская выписка':t.ads_source==='marketplace'?'отчёты площадок':t.ads_source==='unresolved'?'не выбран; результат предварительный':t.ads_source??'не указан')+'.',
   ...(t.opex_accrual_since?['Месяцы начисления расходов: '+t.opex_accrual_since+' — '+t.opex_accrual_until+'.']:[]),
   ...(t.accrual_compatible_window===false?['Для сопоставимой прибыли выберите полный календарный месяц.']:[]),
   ...(t.opex==null?['Операционные расходы не внесены; это не нулевые расходы.']:[])];
  if(metric==='afterOpex'&&t.ads_adjustment!=null)context.calculation=helpMoney(t.profit)+' валовой прибыли + '+helpMoney(t.ads_adjustment)+' корректировки рекламы − '+helpMoney(t.opex)+' расходов = '+helpMoney(t.profit_after_opex)+'.';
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
