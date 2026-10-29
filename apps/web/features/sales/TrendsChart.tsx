'use client';
import {useState} from 'react';
import {ResponsiveContainer,LineChart,Line,XAxis,YAxis,CartesianGrid,Tooltip} from 'recharts';
import {Button} from '../../ui';
import {MobileListMore,useMobileRows} from '../../ui/MobileList';
import {money,number,compact} from '../../lib/format';
import type {Trends} from './Trends';
import styles from './Trends.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
const colors:Record<string,string>={wb:'var(--market-wb)',ozon:'var(--market-ozon)'};
const day=(value:string)=>value.slice(8,10)+'.'+value.slice(5,7);
type ChartPoint={day:string;[key:string]:string|number|null};
function dayColumns(providers:{key:string;name:string}[],format:(value:number)=>string):ColumnDef<ChartPoint>[]{return [
 {id:'day',header:'Дата',meta:{help:{id:'sales-trends-chart.a5b49d2e'}},cell:({row:{original:row}})=>row.day},
 ...providers.map((p):ColumnDef<ChartPoint>=>({id:'provider:'+p.key,header:p.name,cell:({row:{original:row}})=>row[p.key]===null?'Нет загрузки':format(Number(row[p.key]))})),
];}
export function TrendsChart({data}:{data:Trends}){
 const [metric,setMetric]=useState<'units'|'revenue'>('units'),[hidden,setHidden]=useState<string[]>([]);
 const providers=(data.providers??[]).filter(p=>!hidden.includes(p.key)),rows:ChartPoint[]=(data.timeline??[]).map(point=>({day:point.day,...Object.fromEntries(providers.map(p=>{const value=point.values[p.key]?.[metric];return [p.key,value==null?null:Number(value)];}))}));
 const visible=useMobileRows(rows,metric+'|'+hidden.join(',')+'|'+data.since+'|'+data.until);
 const format=(value:number)=>metric==='revenue'?money(value):number(value)+' шт.';
 return <section className="fat-panel" aria-label="График продаж по площадкам"><div className={styles.chartHead}><HelpHeading as="h2" help={{id:'sales-trends-chart.373d1176'}}>Продажи по площадкам</HelpHeading><div role="group" aria-label="Показатель графика" className={styles.controls}><Button size="small" variant="secondary" aria-pressed={metric==='units'} onClick={()=>setMetric('units')}>Штуки</Button><Button size="small" variant="secondary" aria-pressed={metric==='revenue'} onClick={()=>setMetric('revenue')}>Выручка</Button></div></div>
  <div className={styles.legend} role="group" aria-label="Площадки на графике">{(data.providers??[]).map(provider=><button className="fat-control" key={provider.key} aria-pressed={!hidden.includes(provider.key)} onClick={()=>setHidden(old=>old.includes(provider.key)?old.filter(p=>p!==provider.key):[...old,provider.key])}><i style={{background:colors[provider.key]}}/>{provider.name}</button>)}</div>
  {providers.length&&rows.length?<div className={styles.chart}><ResponsiveContainer width="100%" height="100%"><LineChart data={rows} margin={{left:0,right:12,top:12,bottom:0}}><CartesianGrid vertical={false} stroke="var(--ds-border)"/><XAxis dataKey="day" tickFormatter={day} minTickGap={24} tickLine={false} axisLine={false} fontSize={11}/><YAxis width={56} tickFormatter={value=>compact(Number(value))} tickLine={false} axisLine={false} fontSize={11}/><Tooltip labelFormatter={value=>String(value)} formatter={(value,name)=>[format(Number(value)),(data.providers??[]).find(p=>p.key===name)?.name??String(name)]}/>{providers.map(provider=><Line key={provider.key} dataKey={provider.key} name={provider.name} stroke={colors[provider.key]} strokeWidth={2} dot={rows.length===1} connectNulls={false} isAnimationActive={false}/>)}</LineChart></ResponsiveContainer></div>:<p className="fat-muted">Выберите площадку, чтобы увидеть её продажи.</p>}
  <details><summary>Данные графика по дням</summary><DataTable data={visible.rows} columns={dayColumns(providers,format)} label="Продажи площадок по дням" stickyHeader={false} sortable={false} rowHeader="day" rowId={row=>row.day} empty="Нет данных за период."/><MobileListMore remaining={visible.remaining} onMore={visible.more}/></details>
  <p className="fat-muted fat-footnote">По дням выбранного периода. Разрыв линии означает, что день не загружен; ноль — день загружен, продаж нет. Выручка по цене продавца, без вычета возвратов.</p>
 </section>;
}
