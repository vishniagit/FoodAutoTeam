'use client';
import {useId} from 'react';
import {Bar,BarChart,Cell,LabelList,ReferenceLine,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts';
import {ChartCategoryTick} from '../../ui/AnalyticsBarChart';
import {HelpHeading} from '../../ui/ContextHelp';
import {helpMoney} from '../../lib/contextHelp';
import {shareLabel,waterfallRows,type ExpenseStructureReport} from './expenseStructure';
import s from './ExpenseStructure.module.css';
import {ChartData} from '../../ui/ChartData';
const compact=(v:number)=>new Intl.NumberFormat('ru-RU',{notation:'compact',maximumFractionDigits:1}).format(v);
export function ExpenseStructureChart({data,onSelect,selected}:{data:ExpenseStructureReport;selected?:string;onSelect:(key:string)=>void}){
 const pattern=useId().replace(/:/g,''),rows=waterfallRows(data);
 const color=(row:typeof rows[number])=>row.key==='revenue'?'var(--ds-brand)':row.key==='profit'?Number(row.share)<0?'var(--ds-danger)':'var(--ds-success)':row.complete?'var(--ds-muted)':`url(#${pattern})`;
 return <section className={s.panel} aria-label="Водопад расходов"><HelpHeading as="h2" help={{id:'finance-structure.waterfall'}}>Из каждых 100 ₽ выручки</HelpHeading>
  <p>Нажмите группу, чтобы увидеть её статьи. Неполные расходы отмечены подписью и штриховкой; полный остаток доступен после устранения пробелов.</p>
  <div className={s.chartDesktop} style={{height:rows.length*38+40}}><ResponsiveContainer width="100%" height="100%"><BarChart layout="vertical" data={rows} margin={{left:0,right:100,top:8,bottom:8}}>
   <defs><pattern id={pattern} width="7" height="7" patternUnits="userSpaceOnUse"><rect width="7" height="7" fill="var(--ds-surface-soft)"/><path d="M0 7L7 0" stroke="var(--ds-muted)"/></pattern></defs>
   <XAxis type="number" domain={[Math.min(0,...rows.flatMap(r=>r.range)), 'auto']} tickFormatter={v=>compact(Number(v))+' %'} axisLine={false} tickLine={false}/>
   <YAxis type="category" dataKey="label" tick={<ChartCategoryTick width={122}/>} width={138} interval={0} axisLine={false} tickLine={false}/>
   <ReferenceLine x={0} stroke="var(--ds-border)"/>
   <Tooltip content={({active,payload})=>{const row=payload?.[0]?.payload as typeof rows[number]|undefined;return active&&row?<div className={s.tooltip}><strong>{row.label}</strong><div>{helpMoney(row.amount)} · {shareLabel(row.share)}</div><div>{row.source}</div>{!row.complete&&<div>оценка / нет данных</div>}</div>:null}}/>
   <Bar dataKey="range" isAnimationActive={false} maxBarSize={22}><LabelList dataKey="share" position="right" formatter={v=>v==null?'нет данных':shareLabel(String(v))} fill="var(--ds-text)"/>{rows.map(row=><Cell key={row.key} fill={color(row)} fillOpacity={row.key===selected||row.key==='profit'||row.key==='revenue'?1:0.65} onClick={()=>onSelect(row.key)}/>)}</Bar>
  </BarChart></ResponsiveContainer></div>
  <div className={s.mobileChart}>{rows.some(r=>Number(r.share)<0)&&<p>Размеры сегментов показывают абсолютные доли; возвраты и убыток подписаны со знаком в списке.</p>}<div className={s.strip} aria-hidden="true">{rows.filter(r=>r.key!=='revenue'&&r.share!=null).map(row=><span key={row.key} className={!row.complete?s.estimate:undefined} style={{flexGrow:Math.abs(Number(row.share)),background:row.complete?color(row):undefined}}/>)}</div><ul>{rows.map(row=><li key={row.key}><button type="button" onClick={()=>onSelect(row.key)}>{row.label}</button><strong>{shareLabel(row.share)}</strong>{!row.complete&&<small>{row.share==null?'нет данных':'оценка'}</small>}</li>)}</ul></div>
  <ChartData rows={rows.map(row=>({key:row.key,label:row.label,value:helpMoney(row.amount)+' · '+shareLabel(row.share),note:row.source+(!row.complete?' · оценка / нет данных':'')}))}/>
 </section>;
}
