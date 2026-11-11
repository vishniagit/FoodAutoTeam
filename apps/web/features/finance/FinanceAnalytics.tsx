'use client';

import {useState} from 'react';
import Link from 'next/link';
import {Bar,BarChart,CartesianGrid,Cell,ReferenceLine,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts';
import {ChartCategoryTick} from '../../ui/AnalyticsBarChart';
import {money} from '../../lib/format';
import type {FinanceOverview} from './Finance';
import {financeAnalytics,rankedProducts,type ProductMetric} from './analytics';
import styles from './FinanceAnalytics.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {ChartData} from '../../ui/ChartData';

const compact=(v:number)=>new Intl.NumberFormat('ru-RU',{notation:'compact',maximumFractionDigits:1}).format(v);
const colors={revenue:'var(--ds-brand)',payout:'var(--ds-success)',fee:'var(--ds-danger)',loss:'var(--ds-danger)'};
const tooltipStyle={borderRadius:14,border:'1px solid var(--ds-border)',fontSize:12,boxShadow:'0 8px 24px #31214d12'};
const short=(name:string)=>name.length>22?name.slice(0,21)+'…':name;
// «Яндекс Маркет · Яндекс Маркет · FBS» does not fit under a bar on a phone: the axis names the
// marketplace (the tooltip keeps the cabinet) unless two bars would then read the same.
const marketplaceTick=(rows:readonly {name:string}[])=>{const heads=rows.map(row=>row.name.split(' · ')[0]);return (name:string)=>{const head=name.split(' · ')[0];return heads.filter(item=>item===head).length===1?head:short(name);};};

/** Charts under the profit tiles: revenue against payout, deductions by article and the products that move the result. */
export function FinanceAnalytics({data}:{data:FinanceOverview}){
 const [metric,setMetric]=useState<ProductMetric>('profit');
 const summary=financeAnalytics(data),ranked=rankedProducts(data,metric);
 const hasProductCost=data.products.some(p=>!p.shared&&p.cost!=null&&Number(p.cost)>0);
 const top=Math.max(1,...ranked.map(p=>Math.abs(p.value))),height=Math.max(240,summary.fees.length*24+40);
 return <section className={styles.analytics} aria-label="Финансовая аналитика">
  <div className={styles.grid}>
   <article data-ui="record-card" className={styles.card} aria-labelledby="finance-provider-title" data-help-anchor>
    <div className={styles.cardHead}><HelpHeading as="h3" help={{id:'finance-finance-analytics.1e2db204'}} id="finance-provider-title">Выручка и выплаты</HelpHeading><div className={styles.legend}><span><i style={{background:colors.revenue}}/>Выручка</span><span><i style={{background:colors.payout}}/>К выплате</span></div></div>
    {summary.providers.some(p=>p.revenue!==0||p.payout!==0)?<div className={styles.chart} style={{height}}><ResponsiveContainer width="100%" height="100%"><BarChart data={summary.providers} margin={{top:12,right:12,left:0,bottom:8}}><CartesianGrid vertical={false} stroke="var(--ds-border)"/><XAxis dataKey="name" tickLine={false} axisLine={false} fontSize={12} tickFormatter={marketplaceTick(summary.providers)} interval={0}/><YAxis tickFormatter={compact} tickLine={false} axisLine={false} fontSize={12} width={58}/><Tooltip formatter={(v)=>money(Number(v))} contentStyle={tooltipStyle} cursor={{fill:'var(--ds-surface-soft)'}}/><ReferenceLine y={0} stroke="var(--ds-border-strong)"/><Bar dataKey="revenue" name="Выручка" fill={colors.revenue} radius={[5,5,0,0]} maxBarSize={48} isAnimationActive={false}/><Bar dataKey="payout" name="К выплате" fill={colors.payout} radius={[5,5,0,0]} maxBarSize={48} isAnimationActive={false}/></BarChart></ResponsiveContainer></div>:<p className={styles.empty}>За выбранный период нет выручки и выплат.</p>}
    <ChartData rows={summary.providers.map((p,i)=>({key:String(i),label:p.name,value:money(p.revenue),note:'К выплате: '+money(p.payout)}))}/>
   </article>
   <article data-ui="record-card" className={styles.card+' '+styles.feeCard} aria-labelledby="finance-fee-title" data-help-anchor>
    <div className={styles.cardHead}><HelpHeading as="h3" help={{id:'finance-finance-analytics.3ad39814'}} id="finance-fee-title">Удержания по статьям</HelpHeading></div>
    {summary.fees.length?<div className={styles.chart} style={{height}}><ResponsiveContainer width="100%" height="100%"><BarChart layout="vertical" data={summary.fees} margin={{top:8,right:16,left:0,bottom:4}}><CartesianGrid horizontal={false} stroke="var(--ds-border)"/><XAxis type="number" tickFormatter={compact} tickLine={false} axisLine={false} fontSize={12}/><YAxis type="category" dataKey="name" tick={<ChartCategoryTick/>} interval={0} tickLine={false} axisLine={false} width={116}/><Tooltip formatter={(v)=>money(Number(v))} contentStyle={tooltipStyle} cursor={{fill:'var(--ds-surface-soft)'}}/><ReferenceLine x={0} stroke="var(--ds-border-strong)"/><Bar dataKey="amount" name="Удержания" radius={4} maxBarSize={16} isAnimationActive={false}>{summary.fees.map(p=><Cell key={p.name} fill={p.amount<0?colors.payout:colors.fee}/>)}</Bar></BarChart></ResponsiveContainer></div>:<p className={styles.empty}>Нет загруженных удержаний за этот период.</p>}
    <p className={styles.note}>Минус — возврат удержаний{data.providers.some(p=>p.unknown.length>0)&&'; незагруженные статьи не включены'}.</p>
    <ChartData rows={summary.fees.map(p=>({key:p.name,label:p.name,value:money(p.amount)}))}/>
   </article>
   {!hasProductCost?<p className={styles.costPrompt}>Для рейтинга товаров нужна себестоимость. <Link className="fat-link" href="/finance/calculations/costs">Заполнить себестоимость</Link></p>:<article data-ui="record-card" className={`${styles.card} ${styles.wide}`} aria-labelledby="finance-products-title" data-help-anchor>
    <div className={styles.rankingHead}><div className={styles.cardHead}><HelpHeading as="h3" help={{id:'finance-finance-analytics.daf8930e'}} id="finance-products-title">Товары, которые влияют на результат</HelpHeading></div><div className="fat-segmented" role="group" aria-label="Показатель рейтинга товаров">{([['profit','Прибыль'],['revenue','Выручка'],['loss','Убытки']] as const).map(([key,label])=><button className="fat-control" key={key} aria-pressed={metric===key} onClick={()=>setMetric(key)}>{label}</button>)}</div></div>
    {ranked.length?<ol className={styles.productList} aria-label={metric==='loss'?'Наибольший убыток':metric==='revenue'?'Наибольшая выручка':'Наибольшая прибыль'}>{ranked.map((p,i)=><li key={p.id??p.code+i}><span className={styles.rank}>{i+1}</span><div>{p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:<strong>{p.name}</strong>}<small>{p.code||'Без артикула'}</small></div><span className={styles.bar} aria-hidden="true"><i data-tone={p.value<0?'loss':metric} style={{width:Math.max(4,Math.abs(p.value)*100/top)+'%'}}/></span><strong data-negative={p.value<0}>{money(p.value)}</strong></li>)}</ol>
    :<p className={styles.empty}>{metric==='loss'?'Среди товаров с рассчитанной прибылью убытков нет.':metric==='profit'?data.products.some(p=>p.unit_basis_known===false)?'Нет товаров с рассчитанной ненулевой прибылью. Проверьте комплектацию предложений.':'Нет товаров с рассчитанной ненулевой прибылью. Укажите себестоимость в таблице ниже.':'За выбранный период нет товаров с выручкой.'}</p>}
    <p className={styles.note}>До 6 товаров. Общие расходы площадок не входят в рейтинг.{metric!=='revenue'&&' Товары без себестоимости не включены.'}</p>
   </article>}
  </div>
 </section>;
}
