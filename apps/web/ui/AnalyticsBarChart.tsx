'use client';
import {Bar,BarChart,CartesianGrid,Cell,ReferenceLine,ResponsiveContainer,Text,Tooltip,XAxis,YAxis} from 'recharts';
import {money,number} from '../lib/format';
import styles from './AnalyticsBarChart.module.css';
import {ContextHelp} from './ContextHelp';
import type {HelpReference} from '../lib/contextHelp';

export type AnalyticsRow={name:string;value:number;comparison?:number;color?:string};
export function ChartCategoryTick({x=0,y=0,payload,width=108}:{x?:number;y?:number;payload?:{value?:string};width?:number}){
 const label=String(payload?.value??'');
 return <g><title>{label}</title><Text x={x-8} y={y} width={width} maxLines={1} textAnchor="end" verticalAnchor="middle" style={{fontSize:12,fontFamily:'var(--ui-font)'}}>{label}</Text></g>;
}
export function AnalyticsBarChart({title,description,rows,unit='count',valueLabel='Количество',comparisonLabel,note,empty='Нет данных для графика.',moneyFractionDigits=0,help}:{title:string;description:string;rows:AnalyticsRow[];unit?:'count'|'money'|'days';valueLabel?:string;comparisonLabel?:string;note?:string;empty?:string;moneyFractionDigits?:number;help?:HelpReference}){
 const format=(v:number)=>unit==='money'?(moneyFractionDigits?new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:moneyFractionDigits}).format(v):money(v)):number(v)+(unit==='days'?' дн.':'');
 return <section className={styles.card} aria-label={title} data-help-anchor><div className={styles.head}><h3>{title}{help&&<ContextHelp help={help}/>}</h3><p>{description}</p></div>
 {comparisonLabel&&<div className={styles.legend}><span><i style={{background:'var(--ds-brand)'}}/>{valueLabel}</span><span><i style={{background:'var(--neutral-300)'}}/>{comparisonLabel}</span></div>}
 {rows.length?<><div className={styles.chart} style={{height:Math.max(220,rows.length*(comparisonLabel?52:38)+40)}}><ResponsiveContainer width="100%" height="100%"><BarChart layout="vertical" data={rows} margin={{top:12,right:16,left:0,bottom:8}}><CartesianGrid horizontal={false} stroke="var(--ds-border)"/><XAxis type="number" tickFormatter={v=>new Intl.NumberFormat('ru-RU',{notation:'compact',maximumFractionDigits:1}).format(Number(v))} tickLine={false} axisLine={false} fontSize={12}/><YAxis type="category" dataKey="name" tick={<ChartCategoryTick/>} interval={0} tickLine={false} axisLine={false} width={120}/><Tooltip formatter={v=>format(Number(v))} contentStyle={{borderRadius:10,border:'1px solid var(--ds-border)',fontSize:12,fontFamily:'var(--ui-font)'}} cursor={{fill:'var(--ds-surface-soft)'}}/><ReferenceLine x={0} stroke="var(--ds-border-strong)"/>{comparisonLabel&&<Bar dataKey="comparison" name={comparisonLabel} fill="var(--neutral-300)" radius={4} maxBarSize={16} isAnimationActive={false}/>}<Bar dataKey="value" name={valueLabel} radius={4} maxBarSize={22} isAnimationActive={false}>{rows.map((p,i)=><Cell key={i} fill={p.color??(p.value<0?'var(--ds-danger)':'var(--ds-brand)')}/>)}</Bar></BarChart></ResponsiveContainer></div><details className={styles.details}><summary>Данные графика</summary><ul>{rows.map((p,i)=><li key={i}><span>{p.name}</span><strong>{format(p.value)}{comparisonLabel&&p.comparison!==undefined&&<small>{comparisonLabel}: {format(p.comparison)}</small>}</strong></li>)}</ul></details></>:<p className={styles.empty}>{empty}</p>}
 {note&&<p className={styles.note}>{note}</p>}
 </section>;
}
