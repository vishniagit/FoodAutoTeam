'use client';
import {useState} from 'react';
import {CalendarDays,TrendingUp,TrendingDown} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import {AnalyticsBarChart} from '../../ui/AnalyticsBarChart';
import {money,number} from '../../lib/format';
import {salesMovement,salesSummary,type SalesProduct,type SalesFocus} from './analytics';
import styles from '../../ui/OverviewTiles.module.css';

export function SalesAnalytics({products,since,until,net,complete,previousComplete}:{products:SalesProduct[];since:string;until:string;net:string;complete:boolean;previousComplete:boolean}){
 const [focus,setFocus]=useState<SalesFocus>('impact'),s=salesSummary(products,since,until,net);
 return <><MetricTiles label="Отклонения продаж" items={[
  {label:'Выручка в день',value:money(s.daily),icon:CalendarDays,tone:'blue',note:`По ${number(s.days)} календарным дням периода${complete?'':' · данные неполные'}`},
  {label:'Товары с ростом выручки',value:number(s.growth),icon:TrendingUp,tone:'mint',note:'Включая товары с продажами только в текущем периоде'},
  {label:'Товары с падением выручки',value:number(s.drop),icon:TrendingDown,tone:s.drop?'rose':'mint',note:'По сравнению с предыдущим периодом'},
 ]}/><div className={styles.toolbar}><h2>Что изменило выручку</h2><div className="fat-segmented" role="group" aria-label="Отклонения выручки">{([['impact','Влияние'],['growth','Рост'],['drop','Падение']] as const).map(([key,label])=><button className="fat-control" key={key} aria-pressed={focus===key} onClick={()=>setFocus(key)}>{label}</button>)}</div></div>
 <AnalyticsBarChart title="Вклад товаров в изменение выручки" description="До 6 товаров · разница в рублях к предыдущему периоду" rows={salesMovement(products,focus).map(p=>({...p,color:p.value<0?'#bd5267':'#469a88'}))} unit="money" valueLabel="Изменение выручки" empty={focus==='drop'?'По загруженным данным падений выручки нет.':focus==='growth'?'По загруженным данным роста выручки нет.':'По загруженным данным выручка товаров не изменилась.'} note={'Положительные значения — рост, отрицательные — падение. График учитывает весь выбранный период.'+(complete&&previousComplete?'':' Сравнение предварительное: текущий или предыдущий период загружен не полностью.')}/></>;
}
