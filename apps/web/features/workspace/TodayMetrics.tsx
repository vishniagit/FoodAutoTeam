'use client';
import {useQuery} from '@tanstack/react-query';
import {Boxes,Percent,ShoppingBag,Wallet} from 'lucide-react';
import {api} from '../../lib/api';
import {dayRange,money,number,percent} from '../../lib/format';
import {KpiRow,type KpiItem} from '../../ui';
import {useSession} from './AppShell';
import type {Day} from './MyDay';
import styles from './MyDay.module.css';
import {responseHelpContext} from '../../lib/contextHelp';
type Point={day:string;value:number|string|null};
type Metric={value:number|string|null;delta?:string|null;complete?:boolean;daily:Point[]};
export type TodayReport={since:string;until:string;revenue?:Metric;orders?:Metric&{providers:string[]};stock?:{previous:number|null;daily:Point[]};margin?:Metric&{known?:string|null;cost_coverage?:string|null;cost_missing_count?:number;cost_missing_revenue_share?:string|null;gaps:{title:string}[]}};
const unavailable=(error:unknown)=>typeof error==='object'&&error!==null&&'status' in error&&(error.status===404||error.status===501);
const date=(at:Date)=>at.toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
const trend=(points:Point[]|undefined)=>points?.map(point=>point.value===null?null:Number(point.value));
const delta=(value:string|null|undefined,unit='%')=>value==null?undefined:(Number(value)>0?'+':'')+number(value)+' '+unit+' к прошлому периоду';
export function TodayMetrics({day}:{day:Day}){
 const user=useSession(),can=(permission:string)=>user.permissions.includes(permission);
 const until=date(new Date(new Date(day.generated_at).getTime()-86400000));
 const query=useQuery({queryKey:['today-metrics',until],queryFn:()=>api<TodayReport>('/v2/me/metrics?until='+until),enabled:user.permissions.some(permission=>['marketplace_reports.read','sales.read','catalog.read','finance.read'].includes(permission)),retry:(count,error)=>!unavailable(error)&&count<3,refetchInterval:300000});
 if(unavailable(query.error))return <p className={styles.note} role="status">Показатели появятся после обновления сервера</p>;
 const report=query.data,items:KpiItem[]=[],low=day.kpis.find(item=>item.label==='Заканчиваются');
 const period=report?.since&&report.until?dayRange(report.since,report.until):'30 завершённых дней по московскому времени';
 const failed=query.error?'Не удалось загрузить показатель':undefined;
 if(can('marketplace_reports.read')){
  const value=report?.revenue;
  items.push({label:'Выручка за 30 закрытых дней',help:{id:'workspace-today-metrics.20243ff4',context:{value:value?.value,unit:'money',since:report?.since,until:report?.until,source:'WB и Ozon · загруженная история',complete:value?.complete}} as const,value:value?.value!=null?money(value.value):'—',icon:Wallet,href:report?'/sales?from='+report.since+'&to='+report.until:'/sales',delta:delta(value?.delta),deltaTone:Number(value?.delta)>=0?'success':'danger',trend:trend(value?.daily),note:failed??(!value?'Загружаем продажи':period+' · после возвратов'+(!value.complete?' · неполные данные':'')),hint:'Оперативные продажи. '+period+' по МСК, до вчерашнего дня включительно. На «Продажах» по умолчанию включён сегодняшний день. Переход откроет тот же период.'});
 }
 if(can('sales.read')){
  const value=report?.orders;
  items.push({label:'Заказано за 30 закрытых дней',help:{id:'workspace-today-metrics.f12d78fd',context:{value:value?.value,unit:'number',since:report?.since,until:report?.until,source:'WB и Ozon · загруженная история',complete:value?.complete}} as const,value:value?.value!=null?number(value.value):'—',icon:ShoppingBag,href:value?.complete?'/sales/funnel':'/settings/integrations',delta:delta(value?.delta),deltaTone:Number(value?.delta)>=0?'success':'danger',trend:trend(value?.daily),note:failed??(value?.complete?'Единицы в заказах, без отмен · '+period:'История заказов ещё загружается'),hint:period+'. WB и Ozon, FBO и FBS. Заказы считаются по дате заказа; «Продано» на экране продаж — по дате продажи, поэтому показатели различаются.'});
 }
 if(can('catalog.read')){
  const previous=report?.stock?.previous,difference=low&&previous!=null?Number(low.value)-previous:null;
  items.push({label:'Риск нехватки товара',help:{id:'workspace-today-metrics.d99cfccc'} as const,value:low?number(low.value):'—',icon:Boxes,href:can('procurement.read')?'/supply':'/products',delta:difference===null?undefined:(difference>0?'+':'')+number(difference)+' к началу периода',deltaTone:difference===null?'neutral':difference<=0?'success':'danger',trend:trend(report?.stock?.daily),note:'Сейчас · запас меньше 21 дня',hint:'История за '+period+'. По сохранённым остаткам каждого дня и продажам за предыдущие 30 дней. Используются текущие связи товаров и коэффициенты упаковки; дни без источников пропущены.'});
 }
 if(can('finance.read')){
  const value=report?.margin,shown=value?.value??value?.known,partial=value?.value==null&&value?.known!=null;
  items.push({label:'Маржа за 30 дней',help:{id:'workspace-today-metrics.23015c41',context:{value:shown,unit:'percent',since:report?.since,until:report?.until,source:'WB и Ozon · загруженная история',complete:value?.complete}} as const,value:percent(shown==null?null:Number(shown)),icon:Percent,href:report?'/finance/structure?from='+report.since+'&to='+report.until:'/finance/structure',delta:delta(value?.delta,'п. п.'),deltaTone:Number(value?.delta)>=0?'success':'danger',trend:trend(value?.daily),note:failed??(partial?(value?.cost_missing_count===0?'Неполная: источники загружены не полностью':`Неполная: без ${value?.cost_missing_count??'части'} товаров без себестоимости · ${value?.cost_missing_revenue_share!=null?number(value.cost_missing_revenue_share)+' % выручки':'покрытие '+(value?.cost_coverage??'неизвестно')+' % выручки'}`):value?.value==null?'Нужны полные расходы и себестоимость':'Прибыль / выручка'),hint:period+'. Ежедневная маржа рассчитывается только по полным источникам и указанной себестоимости. '+(value?.gaps?.map(gap=>gap.title).join('; ')??'')});
 }
 return <><KpiRow items={items} label="Показатели за 30 дней" help={{id:'workspace-today-metrics.block',context:responseHelpContext(report)}}/>{query.error&&<p className={styles.note}>Не удалось обновить показатели. <button className="fat-link-button" onClick={()=>void query.refetch()}>Повторить</button></p>}</>;
}
