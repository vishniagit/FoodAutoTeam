'use client';
import Link from 'next/link';
import type {FinanceOverview} from './Finance';
import {opexMoney} from './opex';
import {financeMetricHelp} from './contextHelp';
import {ContextHelp} from '../../ui/ContextHelp';
import {number} from '../../lib/format';
import type {HelpReference} from '../../lib/contextHelp';
import styles from './FinanceQuality.module.css';

const warn=(help:HelpReference,...notes:(string|false|undefined)[]):HelpReference=>({...help,context:{...help.context,warnings:[...help.context?.warnings??[],...notes.filter((note):note is string=>!!note)]}});
/** Expenses and profit after them in one line; the explanations live in the help popups. */
export function FinanceExpenseSummary({data}:{data:FinanceOverview}){
 const t=data.total,partial=t.profit_after_opex==null&&t.profit_after_opex_known!=null,monthly=t.accrual_compatible_window===false;
 const after=t.profit_after_opex??t.profit_after_opex_known;
 const range={from:data.since,to:data.until},link='/finance/expenses?'+new URLSearchParams(range);
 const month=data.until.slice(0,7),[year,monthNumber]=month.split('-').map(Number);
 const fullMonth='/finance?'+new URLSearchParams({period:'month',from:month+'-01',to:month+'-'+new Date(Date.UTC(year,monthNumber,0)).getUTCDate()});
 const missing=partial?`Неполная: без ${t.cost_missing_count??data.gaps.find(g=>g.key==='cost')?.count??'части'} товаров без себестоимости (${t.cost_missing_revenue_share!=null?number(t.cost_missing_revenue_share)+' % выручки':'покрытие '+(t.cost_coverage??'неизвестно')+' % выручки'}).`:t.opex!=null&&t.profit==null?'Для прибыли после расходов сначала укажите себестоимость товаров.':undefined;
 const basis=['Оплата производства, переводы и тело кредитов участвуют в движении денег; в операционные расходы они не входят.','Общие расходы учтены по месяцу начисления, включая внесённые налоги; проценты по кредитам показаны отдельно.'];
 return <section className={styles.expenses} aria-label="Общие расходы и прибыль">
  <dl>
   <div><dt><Link className="fat-link" href={link}>{monthly?'Расходы за месяцы периода':'Операционные расходы'}</Link><ContextHelp help={warn(financeMetricHelp(data,'opex'),monthly&&'Расходы начислены за календарные месяцы.',...basis)}/></dt><dd>{t.opex==null?<span className="fat-muted">не внесены</span>:opexMoney(t.opex)}</dd>
    <dd data-help-anchor>{monthly&&t.opex_prorated!=null&&<><span>Пропорционально дням</span> <b>{opexMoney(t.opex_prorated)}</b> <small>оценка</small><ContextHelp help={{id:'finance.opex-prorated',context:{value:t.opex_prorated,unit:'money',since:data.since,until:data.until,source:'Журнал расходов по месяцам начисления',complete:false}}}/></>}</dd>
    <dd><Link className="fat-link" href={'/finance/structure?'+new URLSearchParams(range)}>Структура расходов</Link>{monthly&&<Link className="fat-link" href={fullMonth}>Показать полный месяц</Link>}</dd></div>
   <div><dt><Link className="fat-link" href={link}>Прибыль после расходов</Link><ContextHelp help={warn(financeMetricHelp(data,'afterOpex'),missing)}/></dt><dd>{after==null?<span className="fat-muted">—</span>:<span>{opexMoney(after)}</span>}</dd><dd>{partial?<small>неполная</small>:after==null&&t.opex!=null&&t.profit==null&&<small>нужна себестоимость</small>}</dd></div>
  </dl>
 </section>;
}
