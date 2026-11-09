'use client';
import {useId,useState} from 'react';
import {ChevronDown} from 'lucide-react';
import {AnalyticsBarChart} from '../../ui/AnalyticsBarChart';
import {number} from '../../lib/format';
import {salesMovement,salesSummary,type SalesProduct,type SalesFocus} from './analytics';
import {ContextHelp} from '../../ui/ContextHelp';
import {useDisplayPreferences} from '../../ui/DisplayControls';
import css from './Sales.module.css';
const CLOSED={open:false};

/** Rarely needed on a daily look, so it stays folded until opened; the choice is remembered in this browser. */
export function SalesAnalytics({products,since,until,net,complete,previousComplete}:{products:SalesProduct[];since:string;until:string;net:string;complete:boolean;previousComplete:boolean}){
 const [focus,setFocus]=useState<SalesFocus>('impact'),s=salesSummary(products,since,until,net),id=useId(),{values:{open},setOption}=useDisplayPreferences('sales-changes',CLOSED);
 return <section className={css.changes} aria-label="Что изменило выручку">
  <div className={css.changesHead}><h2><button type="button" aria-expanded={open} aria-controls={id} onClick={()=>setOption('open',!open)}><ChevronDown size={18} aria-hidden="true"/>Что изменило выручку</button><ContextHelp help={{id:'sales-sales-analytics.955ef428',context:{warnings:['Товары с выручкой выше или ниже, чем в равном предыдущем периоде; рост включает товары с продажами только в текущем периоде']}}}/></h2><small>растут {number(s.growth)} · падают {number(s.drop)}</small>
   {open&&<div className="fat-segmented" role="group" aria-label="Отклонения выручки">{([['impact','Влияние'],['growth','Рост'],['drop','Падение']] as const).map(([key,label])=><button className="fat-control" key={key} aria-pressed={focus===key} onClick={()=>setFocus(key)}>{label}</button>)}</div>}</div>
  <div id={id} hidden={!open}>{open&&<AnalyticsBarChart title="Вклад товаров в изменение выручки" description="До 6 товаров · разница в рублях к предыдущему периоду" rows={salesMovement(products,focus).map(p=>({...p,color:p.value<0?'var(--chart-5)':'var(--chart-2)'}))} unit="money" valueLabel="Изменение выручки" empty={focus==='drop'?'По загруженным данным падений выручки нет.':focus==='growth'?'По загруженным данным роста выручки нет.':'По загруженным данным выручка товаров не изменилась.'} note={'Положительные значения — рост, отрицательные — падение. График учитывает весь выбранный период.'+(complete&&previousComplete?'':' Сравнение предварительное: текущий или предыдущий период загружен не полностью.')} help={{id:'sales-sales-analytics.99ee136e'}}/>}</div>
 </section>;
}
