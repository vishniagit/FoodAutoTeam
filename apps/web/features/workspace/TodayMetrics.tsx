'use client';
import {useQuery} from '@tanstack/react-query';
import {Boxes,Percent,ShoppingBag,Wallet} from 'lucide-react';
import {api} from '../../lib/api';
import {money,number,percent} from '../../lib/format';
import {KpiRow,type KpiItem} from '../../ui';
import {useSession} from './AppShell';
import type {Day} from './MyDay';
type Sales={since:string;until:string;complete:boolean;previous_complete:boolean;total:{current:{net:string};previous:{net:string}};daily:Record<string,string>[]};
type Finance={total:{revenue:string;profit:string|null;complete:boolean}};
type Funnel={connected:boolean;period:{now:{start:string;end:string};before:{start:string;end:string}}|null;totals:{now:{orderCount:number};before:{orderCount:number}}};
const date=(at:Date)=>at.toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
const comparison=(current:number,previous:number)=>previous?((current-previous)*100/Math.abs(previous)):null;
const delta=(value:number|null)=>value===null?undefined:(value>0?'+':'')+number(value)+' % к прошлому периоду';
const margin=(value:Finance|undefined)=>value?.total.complete&&value.total.profit!==null&&Number(value.total.revenue)!==0?Number(value.total.profit)*100/Number(value.total.revenue):null;
export function TodayMetrics({day}:{day:Day}){
 const user=useSession(),can=(permission:string)=>user.permissions.includes(permission),end=new Date(day.generated_at),since=date(new Date(end.getTime()-29*86400000)),until=date(end),beforeEnd=date(new Date(end.getTime()-30*86400000)),beforeStart=date(new Date(end.getTime()-59*86400000));
 const period='since='+since+'&until='+until,previous='since='+beforeStart+'&until='+beforeEnd;
 const sales=useQuery({queryKey:['sales-overview','today',period],queryFn:()=>api<Sales>('/v2/sales/overview?'+period),enabled:can('marketplace_reports.read')});
 const finance=useQuery({queryKey:['finance-overview','today',period],queryFn:()=>api<Finance>('/v2/finance/overview?'+period),enabled:can('finance.read')});
 const baseline=useQuery({queryKey:['finance-overview','today',previous],queryFn:()=>api<Finance>('/v2/finance/overview?'+previous),enabled:can('finance.read')});
 const funnel=useQuery({queryKey:['sales-funnel','today'],queryFn:()=>api<Funnel>('/v2/sales/funnel'),enabled:can('sales.read')});
 const items:KpiItem[]=[],s=sales.data,f=funnel.data,m=margin(finance.data),old=margin(baseline.data),low=day.kpis.find(item=>item.label==='Заканчиваются');
 if(can('marketplace_reports.read')){
  const change=s?.complete&&s.previous_complete?comparison(Number(s.total.current.net),Number(s.total.previous.net)):null;
  items.push({label:'Выручка за 30 дней',value:s?money(s.total.current.net):'—',icon:Wallet,href:'/sales',delta:delta(change),deltaTone:change===null?'neutral':change>=0?'success':'danger',trend:s?.complete?s.daily.map(row=>Object.entries(row).filter(([key])=>key!=='day').reduce((sum,[,value])=>sum+Number(value),0)):undefined,note:sales.error?'Не удалось загрузить выручку':!s?'Загружаем продажи':!s.complete?'Данные загружены не полностью':'За вычетом возвратов',hint:s?.complete?'Фактическая дневная выручка за 30 дней':'График появится после полной загрузки продаж'});
 }
 if(can('sales.read'))items.push({label:'Заказы WB',value:f?.period?number(f.totals.now.orderCount):'—',icon:ShoppingBag,href:'/sales/funnel',delta:f?.period?delta(comparison(f.totals.now.orderCount,f.totals.before.orderCount)):undefined,note:funnel.error?'Не удалось загрузить заказы':f?.period?'Последняя полная неделя WB':'Нет загруженных данных о заказах',hint:f?.period?f.period.now.start+' — '+f.period.now.end:'Заказы за 30 дней по всем площадкам пока недоступны'});
 if(can('catalog.read'))items.push({label:'Риск нехватки товара',value:low?number(low.value):'—',icon:Boxes,href:can('procurement.read')?'/supply':'/products',note:'Запас меньше 21 дня',hint:'По текущим остаткам и загруженным продажам. История запаса для сравнения пока недоступна.'});
 if(can('finance.read'))items.push({label:'Маржа за 30 дней',value:percent(m),icon:Percent,href:'/finance',delta:m!==null&&old!==null?(m-old>0?'+':'')+number(m-old)+' п. п. к прошлому периоду':undefined,deltaTone:m!==null&&old!==null?(m>=old?'success':'danger'):'neutral',note:finance.error?'Не удалось загрузить прибыль':m===null?'Нужны полные расходы и себестоимость':'Прибыль / выручка',hint:'История ежедневной маржи пока недоступна; сравнение рассчитано только для двух полных периодов.'});
 return <KpiRow items={items} label="Показатели за 30 дней"/>;
}
