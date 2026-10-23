'use client';
import Link from 'next/link';
import type {FinanceOverview} from './Finance';
import {opexMoney} from './opex';
import {financeMetricHelp} from './contextHelp';
import {ContextHelp} from '../../ui/ContextHelp';
import {Badge} from '../../ui';
import {number} from '../../lib/format';
import styles from './OpexJournal.module.css';

export function FinanceExpenseSummary({data}:{data:FinanceOverview}){
 const t=data.total,partial=t.profit_after_opex==null&&t.profit_after_opex_known!=null;
 const after=t.profit_after_opex??t.profit_after_opex_known;
 const link='/finance/expenses?'+new URLSearchParams({from:data.since,to:data.until});
 const month=data.until.slice(0,7),[year,monthNumber]=month.split('-').map(Number);
 const fullMonth='/finance?'+new URLSearchParams({period:'month',from:month+'-01',to:month+'-'+new Date(Date.UTC(year,monthNumber,0)).getUTCDate()});
 return <section className="fat-panel" aria-label="Общие расходы и прибыль">
  <dl className={styles.totals}>
   <div><dt><Link className="fat-link" href={link}>{t.accrual_compatible_window===false?'Расходы за месяцы периода':'Операционные расходы'}</Link><ContextHelp help={financeMetricHelp(data,'opex')}/></dt><dd>{t.opex==null?'Операционные расходы не внесены':opexMoney(t.opex)}</dd></div>
   <div><dt><Link className="fat-link" href={link}>Прибыль после расходов</Link><ContextHelp help={financeMetricHelp(data,'afterOpex')}/></dt><dd>{after==null?'—':opexMoney(after)}</dd></div>
  </dl>
  {partial&&<p className="fat-muted">Неполная: без {t.cost_missing_count??data.gaps.find(g=>g.key==='cost')?.count??'части'} товаров без себестоимости ({t.cost_missing_revenue_share!=null?number(t.cost_missing_revenue_share)+' % выручки':'покрытие '+(t.cost_coverage??'неизвестно')+' % выручки'}).</p>}
  {t.opex!=null&&t.profit==null&&!partial&&<p className="fat-muted">Для прибыли после расходов сначала укажите себестоимость товаров.</p>}
  {t.accrual_compatible_window===false&&<p className="fat-muted">Расходы начислены за календарные месяцы. {t.opex_prorated!=null&&<span data-help-anchor>Пропорционально дням: {opexMoney(t.opex_prorated)} <Badge tone="warning">оценка</Badge><ContextHelp help={{id:'finance.opex-prorated',context:{value:t.opex_prorated,unit:'money',since:data.since,until:data.until,source:'Журнал расходов по месяцам начисления',complete:false}}}/>. </span>}<Link className="fat-link" href={fullMonth}>Показать полный месяц</Link></p>}
  <details><summary>Состав расходов и реклама</summary>
   <p>Оплата производства, переводы и тело кредитов участвуют в движении денег. В операционные расходы они не входят.</p>
   {t.financial_expenses!=null&&<p>Финансовые расходы: {opexMoney(t.financial_expenses)}. После них: {t.profit_after_financing==null?'—':opexMoney(t.profit_after_financing)}.</p>}
   <p>Реклама в выписке: {t.bank_ads==null?'нет данных':opexMoney(t.bank_ads)}. В удержаниях площадок: {t.marketplace_ads==null?'нет данных':opexMoney(t.marketplace_ads)}.</p>
   {t.ads_source==='unresolved'&&<p>Источник рекламы ещё не выбран владельцем. Банковская реклама показана отдельно и пока исключена из прибыли; результат предварительный.</p>}
  </details>
 </section>;
}
