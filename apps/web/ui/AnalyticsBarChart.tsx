'use client';
import {Bar,BarChart,CartesianGrid,Cell,ReferenceLine,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts';
import {money,number} from '../lib/format';
import styles from './AnalyticsBarChart.module.css';

export type AnalyticsRow={name:string;value:number;comparison?:number;color?:string};
export function AnalyticsBarChart({title,description,rows,unit='count',valueLabel='Количество',comparisonLabel,note,empty='Нет данных для графика.',moneyFractionDigits=0}:{title:string;description:string;rows:AnalyticsRow[];unit?:'count'|'money'|'days';valueLabel?:string;comparisonLabel?:string;note?:string;empty?:string;moneyFractionDigits?:number}){
 const format=(v:number)=>unit==='money'?(moneyFractionDigits?new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:moneyFractionDigits}).format(v):money(v)):number(v)+(unit==='days'?' дн.':'');
 return <section className={styles.card} aria-label={title}><div className={styles.head}><h3>{title}</h3><p>{description}</p></div>
 {comparisonLabel&&<div className={styles.legend}><span><i style={{background:'#6d5ac7'}}/>{valueLabel}</span><span><i style={{background:'#bcb1db'}}/>{comparisonLabel}</span></div>}
 {rows.length?<><div className={styles.chart} style={{height:Math.max(220,rows.length*(comparisonLabel?52:38)+40)}}><ResponsiveContainer width="100%" height="100%"><BarChart layout="vertical" data={rows} margin={{top:12,right:16,left:0,bottom:8}}><CartesianGrid horizontal={false} stroke="#eee9f4"/><XAxis type="number" tickFormatter={v=>new Intl.NumberFormat('ru-RU',{notation:'compact',maximumFractionDigits:1}).format(Number(v))} tickLine={false} axisLine={false} fontSize={11}/><YAxis type="category" dataKey="name" tickFormatter={v=>String(v).length>23?String(v).slice(0,22)+'…':String(v)} tickLine={false} axisLine={false} fontSize={11} width={120}/><Tooltip formatter={v=>format(Number(v))} contentStyle={{borderRadius:14,border:'1px solid #e6e0ed',fontSize:12}} cursor={{fill:'#f4f0fa'}}/><ReferenceLine x={0} stroke="#d3cadf"/>{comparisonLabel&&<Bar dataKey="comparison" name={comparisonLabel} fill="#bcb1db" radius={4} maxBarSize={16} isAnimationActive={false}/>}<Bar dataKey="value" name={valueLabel} radius={4} maxBarSize={22} isAnimationActive={false}>{rows.map((p,i)=><Cell key={i} fill={p.color??(p.value<0?'#bd5267':'#6d5ac7')}/>)}</Bar></BarChart></ResponsiveContainer></div><details className={styles.details}><summary>Данные графика</summary><ul>{rows.map((p,i)=><li key={i}><span>{p.name}</span><strong>{format(p.value)}{comparisonLabel&&p.comparison!==undefined&&<small>{comparisonLabel}: {format(p.comparison)}</small>}</strong></li>)}</ul></details></>:<p className={styles.empty}>{empty}</p>}
 {note&&<p className={styles.note}>{note}</p>}
 </section>;
}
