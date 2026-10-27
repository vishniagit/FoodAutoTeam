'use client';

import {useState} from 'react';
import Link from 'next/link';
import {Bar,BarChart,CartesianGrid,Cell,ReferenceLine,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts';
import {ChartCategoryTick} from '../../ui/AnalyticsBarChart';
import {money,number} from '../../lib/format';
import type {FinanceOverview} from './Finance';
import {financeAnalytics,rankedProducts,type ProductMetric} from './analytics';
import styles from './FinanceAnalytics.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';

const compact=(v:number)=>new Intl.NumberFormat('ru-RU',{notation:'compact',maximumFractionDigits:1}).format(v);
const colors={revenue:'var(--ds-brand)',payout:'var(--ds-success)',fee:'var(--ds-danger)',loss:'var(--ds-danger)'};
const tooltipStyle={borderRadius:14,border:'1px solid var(--ds-border)',fontSize:12,boxShadow:'0 8px 24px #31214d12'};
const short=(name:string)=>name.length>22?name.slice(0,21)+'…':name;
// «Яндекс Маркет · Яндекс Маркет · FBS» does not fit under a bar on a phone: the axis names the
// marketplace (the tooltip keeps the cabinet) unless two bars would then read the same.
const marketplaceTick=(rows:readonly {name:string}[])=>{const heads=rows.map(row=>row.name.split(' · ')[0]);return (name:string)=>{const head=name.split(' · ')[0];return heads.filter(item=>item===head).length===1?head:short(name);};};

export function FinanceAnalytics({data}:{data:FinanceOverview}){
 const [metric,setMetric]=useState<ProductMetric>('profit');
 const summary=financeAnalytics(data),ranked=rankedProducts(data,metric);
 const incomplete=!data.total.complete;
 const hasProductCost=data.products.some(p=>!p.shared&&p.cost!=null&&Number(p.cost)>0);
 const metricLabel=metric==='revenue'?'Выручка':metric==='loss'?'Убыток':'Прибыль';
 return <section className={styles.analytics} aria-label="Финансовая аналитика">
  <div className={styles.heading}><div><span className={styles.eyebrow}>Обзор периода</span><HelpHeading as="h2" help={{id:'finance-finance-analytics.096d7e6a'}}>Финансы в графиках</HelpHeading></div><span className={styles.status} data-warning={incomplete}>{incomplete?'Предварительный расчёт':'Данные полные'}</span></div>
  <dl data-ui="panel" className={styles.indicators}>
   <div><dt>Валовая маржа<ContextHelp help={{id:'finance-finance-analytics.4f629932'}}/></dt><dd data-ui="metric-value" data-negative={summary.margin!==null&&summary.margin<0}>{summary.margin===null?'—':number(summary.margin)+' %'}<small>Прибыль / выручка{incomplete?' · предварительно':''}</small></dd></div>
   <div><dt>Продано, за вычетом возвратов<ContextHelp help={{id:'finance-finance-analytics.db731f78'}}/></dt><dd data-ui="metric-value">{number(summary.units)} <span>шт.</span><small>За выбранный период</small></dd></div>
   <div><dt>Прибыльные товары<ContextHelp help={{id:'finance-finance-analytics.2225fe82'}}/></dt><dd data-ui="metric-value">{number(summary.profitable)}<small>{summary.unknown?`${summary.unknown} товаров без расчёта прибыли`:'По товарам с рассчитанной прибылью'}</small></dd></div>
   <div><dt>Убыточные товары<ContextHelp help={{id:'finance-finance-analytics.e3cf6841'}}/></dt><dd data-ui="metric-value" data-negative={summary.losses>0}>{number(summary.losses)}<small>{summary.losses?'Посмотрите вкладку «Убытки» ниже':'По товарам с рассчитанной прибылью'}</small></dd></div>
  </dl>
  <div className={styles.grid}>
   <article data-ui="record-card" className={styles.card} aria-labelledby="finance-provider-title" data-help-anchor>
    <div className={styles.cardHead}><HelpHeading as="h3" help={{id:'finance-finance-analytics.1e2db204'}} id="finance-provider-title">Выручка и выплаты</HelpHeading><p>Сколько заработали и сколько перечислят площадки</p></div>
    <div className={styles.legend}><span><i style={{background:colors.revenue}}/>Выручка</span><span><i style={{background:colors.payout}}/>К выплате</span></div>
    {summary.providers.some(p=>p.revenue!==0||p.payout!==0)?<div className={styles.chart}><ResponsiveContainer width="100%" height="100%"><BarChart data={summary.providers} margin={{top:12,right:12,left:0,bottom:8}}><CartesianGrid vertical={false} stroke="var(--ds-border)"/><XAxis dataKey="name" tickLine={false} axisLine={false} fontSize={12} tickFormatter={marketplaceTick(summary.providers)} interval={0}/><YAxis tickFormatter={compact} tickLine={false} axisLine={false} fontSize={12} width={58}/><Tooltip formatter={(v)=>money(Number(v))} contentStyle={tooltipStyle} cursor={{fill:'var(--ds-surface-soft)'}}/><ReferenceLine y={0} stroke="var(--ds-border-strong)"/><Bar dataKey="revenue" name="Выручка" fill={colors.revenue} radius={[5,5,0,0]} maxBarSize={48} isAnimationActive={false}/><Bar dataKey="payout" name="К выплате" fill={colors.payout} radius={[5,5,0,0]} maxBarSize={48} isAnimationActive={false}/></BarChart></ResponsiveContainer></div>:<p className={styles.empty}>За выбранный период нет выручки и выплат.</p>}
    <details className={styles.details}><summary>Данные графика</summary><ul>{summary.providers.map((p,i)=><li key={i}><span>{p.name}</span><strong>{money(p.revenue)} / {money(p.payout)}</strong></li>)}</ul></details>
   </article>
   <article data-ui="record-card" className={styles.card} aria-labelledby="finance-fee-title" data-help-anchor>
    <div className={styles.cardHead}><HelpHeading as="h3" help={{id:'finance-finance-analytics.3ad39814'}} id="finance-fee-title">Удержания по статьям</HelpHeading><p>Что влияет на сумму к выплате</p></div>
    {summary.fees.length?<div className={styles.chart} style={{height:Math.max(260,summary.fees.length*38+32)}}><ResponsiveContainer width="100%" height="100%"><BarChart layout="vertical" data={summary.fees} margin={{top:12,right:16,left:0,bottom:8}}><CartesianGrid horizontal={false} stroke="var(--ds-border)"/><XAxis type="number" tickFormatter={compact} tickLine={false} axisLine={false} fontSize={12}/><YAxis type="category" dataKey="name" tick={<ChartCategoryTick/>} interval={0} tickLine={false} axisLine={false} width={116}/><Tooltip formatter={(v)=>money(Number(v))} contentStyle={tooltipStyle} cursor={{fill:'var(--ds-surface-soft)'}}/><ReferenceLine x={0} stroke="var(--ds-border-strong)"/><Bar dataKey="amount" name="Удержания" radius={4} maxBarSize={20} isAnimationActive={false}>{summary.fees.map(p=><Cell key={p.name} fill={p.amount<0?colors.payout:colors.fee}/>)}</Bar></BarChart></ResponsiveContainer></div>:<p className={styles.empty}>Нет загруженных удержаний за этот период.</p>}
    <p className={styles.note}>Отрицательные суммы — возврат удержаний.{data.providers.some(p=>p.unknown.length>0)&&' Незагруженные статьи не включены.'}</p>
    {!!summary.fees.length&&<details className={styles.details}><summary>Данные графика</summary><ul>{summary.fees.map(p=><li key={p.name}><span>{p.name}</span><strong>{money(p.amount)}</strong></li>)}</ul></details>}
   </article>
   {!hasProductCost?<p className={styles.costPrompt}>Для рейтинга товаров нужна себестоимость. <Link className="fat-link" href="/finance/calculations/costs">Заполнить себестоимость</Link></p>:<article data-ui="record-card" className={`${styles.card} ${styles.wide}`} aria-labelledby="finance-products-title" data-help-anchor>
    <div className={styles.rankingHead}><div className={styles.cardHead}><HelpHeading as="h3" help={{id:'finance-finance-analytics.daf8930e'}} id="finance-products-title">Товары, которые влияют на результат</HelpHeading><p>До 6 товаров · {metric==='loss'?'с наибольшим убытком':metric==='revenue'?'по наибольшей выручке':'по наибольшей прибыли'}</p></div><div className="fat-segmented" role="group" aria-label="Показатель рейтинга товаров">{([['profit','Прибыль'],['revenue','Выручка'],['loss','Убытки']] as const).map(([key,label])=><button className="fat-control" key={key} aria-pressed={metric===key} onClick={()=>setMetric(key)}>{label}</button>)}</div></div>
    {ranked.length?<div className={styles.ranking}>
     <div className={styles.chart} style={{height:Math.max(220,ranked.length*42+32)}}><ResponsiveContainer width="100%" height="100%"><BarChart layout="vertical" data={ranked} margin={{top:12,right:16,left:0,bottom:8}}><CartesianGrid horizontal={false} stroke="var(--ds-border)"/><XAxis type="number" tickFormatter={compact} tickLine={false} axisLine={false} fontSize={12}/><YAxis type="category" dataKey="name" tick={<ChartCategoryTick/>} interval={0} tickLine={false} axisLine={false} width={116}/><Tooltip formatter={(v)=>money(Number(v))} contentStyle={tooltipStyle} cursor={{fill:'var(--ds-surface-soft)'}}/><ReferenceLine x={0} stroke="var(--ds-border-strong)"/><Bar dataKey="value" name={metricLabel} radius={4} maxBarSize={22} isAnimationActive={false}>{ranked.map((p,i)=><Cell key={i} fill={p.value<0?colors.loss:metric==='revenue'?colors.revenue:colors.payout}/>)}</Bar></BarChart></ResponsiveContainer></div>
     <ol className={styles.productList}>{ranked.map((p,i)=><li key={p.id??p.code+i}><span className={styles.rank}>{i+1}</span><div>{p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:<strong>{p.name}</strong>}<small>{p.code||'Без артикула'}</small></div><strong data-negative={p.value<0}>{money(p.value)}</strong></li>)}</ol>
    </div>:<p className={styles.empty}>{metric==='loss'?'Среди товаров с рассчитанной прибылью убытков нет.':metric==='profit'?'Нет товаров с рассчитанной ненулевой прибылью. Укажите себестоимость в таблице ниже.':'За выбранный период нет товаров с выручкой.'}</p>}
    <p className={styles.note}>Общие расходы площадок не входят в рейтинг товаров.{metric!=='revenue'&&' Товары без себестоимости не включены.'}{incomplete&&' Прибыль предварительная: часть данных не загружена.'}</p>
   </article>}
  </div>
 </section>;
}
