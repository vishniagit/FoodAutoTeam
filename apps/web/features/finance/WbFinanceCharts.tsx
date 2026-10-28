'use client';
import {useState} from 'react';
import {ChartCategoryTick} from '../../ui/AnalyticsBarChart';
import {Area,Bar,BarChart,CartesianGrid,Cell,ComposedChart,Line,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts';
import type {WbOverview} from './wbFinance';
import {wbDay,wbMoney} from './wbFinance';
import styles from './WbFinance.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {ChartData} from '../../ui/ChartData';
const compact=(value:number)=>new Intl.NumberFormat('ru-RU',{notation:'compact',maximumFractionDigits:1}).format(value);
export function WbFinanceCharts({data}:{data:WbOverview}){
 const [series,setSeries]=useState({revenue:true,payout:true});
 if(!data.ready||!data.total)return null;
 const points=data.daily.map(row=>({day:wbDay(row.day),revenue:Number(row.revenue),payout:Number(row.payout)}));
 const fees=data.lines.filter(row=>row.key!=='compensation'&&Number(row.amount)!==0).map(row=>({name:row.label,value:-Number(row.amount)}));
 return <div className={styles.charts}>
  <section className="fat-panel" aria-label="Динамика финансов WB" data-help-anchor><div className={styles.panelTitle}><div><HelpHeading as="h2" help={{id:'finance-wb-finance-charts.7a4db633'}}>Динамика денег</HelpHeading><p className="fat-muted">По дате операции в отчёте WB</p></div><div className="fat-chips" role="group" aria-label="Линии графика">{(['revenue','payout'] as const).map(key=><button key={key} className="fat-control" aria-pressed={series[key]} onClick={()=>setSeries(previous=>({...previous,[key]:!previous[key]}))}>{key==='revenue'?'Выручка':'Начислено'}</button>)}</div></div>
   <div className={styles.chart}><ResponsiveContainer width="100%" height="100%"><ComposedChart data={points} margin={{left:0,right:12,top:12,bottom:0}}>
    <CartesianGrid stroke="var(--chart-grid)" vertical={false}/><XAxis dataKey="day" tickLine={false} axisLine={false} minTickGap={35} fontSize={12}/><YAxis tickFormatter={compact} width={60} tickLine={false} axisLine={false} fontSize={12}/>
    <Tooltip formatter={(value)=>wbMoney(value==null?null:Number(value),data.currency)}/>
    {series.revenue&&<Area name="Выручка" dataKey="revenue" type="monotone" fill="var(--accent-soft)" stroke="var(--chart-1)" strokeWidth={2} isAnimationActive={false}/>}
    {series.payout&&<Line name="Начислено к выплате" dataKey="payout" type="monotone" stroke="var(--chart-2)" strokeWidth={2.5} dot={false} isAnimationActive={false}/>}
   </ComposedChart></ResponsiveContainer></div>
   <ChartData rows={data.daily.map(row=>({key:row.day,label:wbDay(row.day),value:wbMoney(Number(row.revenue),data.currency),note:'К выплате: '+wbMoney(Number(row.payout),data.currency)}))}/>
  </section>
  <section className="fat-panel" aria-label="Структура удержаний WB" data-help-anchor><HelpHeading as="h2" help={{id:'finance-wb-finance-charts.d3500651'}}>На что ушли деньги</HelpHeading><p className="fat-muted">Отрицательная сумма — возврат удержания</p>
   {fees.length?<><div className={styles.chart}><ResponsiveContainer width="100%" height="100%"><BarChart data={fees} layout="vertical" margin={{left:0,right:16,top:12,bottom:0}}>
    <CartesianGrid horizontal={false} stroke="var(--chart-grid)"/><XAxis type="number" tickFormatter={compact} fontSize={12} tickLine={false} axisLine={false}/><YAxis type="category" dataKey="name" width={132} tick={<ChartCategoryTick width={124}/>} interval={0} tickLine={false} axisLine={false}/><Tooltip formatter={(value)=>wbMoney(value==null?null:Number(value),data.currency)}/>
    <Bar dataKey="value" name="Удержано" radius={[0,4,4,0]} isAnimationActive={false}>{fees.map(row=><Cell key={row.name} fill={row.value<0?'var(--chart-2)':'var(--chart-1)'}/>)}</Bar>
   </BarChart></ResponsiveContainer></div><ChartData rows={fees.map(row=>({key:row.name,label:row.name,value:wbMoney(row.value,data.currency)}))}/></>:<p className={styles.noFees}>В полностью загруженном периоде удержаний нет.</p>}
  </section>
 </div>;
}
