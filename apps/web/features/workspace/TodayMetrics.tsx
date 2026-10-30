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
const loading=<span className={styles.loading} role="img" aria-label="Загружается"/>,unknown=<span className={styles.unknown}>—</span>;
export function TodayMetrics({day}:{day:Day}){
 const user=useSession(),can=(permission:string)=>user.permissions.includes(permission);
 const until=date(new Date(new Date(day.generated_at).getTime()-86400000));
 const query=useQuery({queryKey:['today-metrics',until],queryFn:()=>api<TodayReport>('/v2/me/metrics?until='+until),enabled:user.permissions.some(permission=>['marketplace_reports.read','sales.read','catalog.read','finance.read'].includes(permission)),retry:(count,error)=>!unavailable(error)&&count<3,refetchInterval:300000});
 if(unavailable(query.error))return <p className={styles.note} role="status">Показатели появятся после обновления сервера</p>;
 const report=query.data,items:KpiItem[]=[],low=day.kpis.find(item=>item.label==='Заканчиваются'),wait=!report&&!query.error;
 const period=report?.since&&report.until?dayRange(report.since,report.until):'30 завершённых дней по московскому времени';
 const failed=query.error?'Не удалось загрузить показатель':undefined;
 const shown=(value:string|undefined)=>wait?loading:value??unknown;
 if(can('marketplace_reports.read')){
  const value=report?.revenue;
  items.push({label:'Выручка',help:{id:'workspace-today-metrics.20243ff4',context:{value:value?.value,unit:'money',since:report?.since,until:report?.until,source:'WB и Ozon · загруженная история',complete:value?.complete}} as const,value:shown(value?.value!=null?money(value.value):undefined),icon:Wallet,href:report?'/sales?from='+report.since+'&to='+report.until:'/sales',delta:delta(value?.delta),deltaTone:Number(value?.delta)>=0?'success':'danger',trend:trend(value?.daily),note:failed??(value?'После возвратов'+(!value.complete?' · неполные данные':''):undefined),hint:'Оперативные продажи. '+period+' по МСК, до вчерашнего дня включительно. На «Продажах» по умолчанию включён сегодняшний день. Переход откроет тот же период.'});
 }
 if(can('sales.read')){
  const value=report?.orders;
  items.push({label:'Заказано',help:{id:'workspace-today-metrics.f12d78fd',context:{value:value?.value,unit:'number',since:report?.since,until:report?.until,source:'WB и Ozon · загруженная история',complete:value?.complete}} as const,value:shown(value?.value!=null?number(value.value):undefined),icon:ShoppingBag,href:value?.complete?'/sales/funnel':'/settings/integrations',delta:delta(value?.delta),deltaTone:Number(value?.delta)>=0?'success':'danger',trend:trend(value?.daily),note:failed??(wait?undefined:value?.complete?'Единицы в заказах, без отмен':'Неполная история заказов'),hint:period+'. WB и Ozon, FBO и FBS. Заказы считаются по дате заказа; «Продано» на экране продаж — по дате продажи, поэтому показатели различаются.'});
 }
 if(can('catalog.read')){
  const previous=report?.stock?.previous,difference=low&&previous!=null?Number(low.value)-previous:null;
  items.push({label:'Риск нехватки товара',help:{id:'workspace-today-metrics.d99cfccc'} as const,value:low?number(low.value):unknown,icon:Boxes,href:can('procurement.read')?'/supply':'/products',delta:difference===null?undefined:(difference>0?'+':'')+number(difference)+' к началу периода',deltaTone:difference===null?'neutral':difference<=0?'success':'danger',trend:trend(report?.stock?.daily),note:'Сейчас · запас меньше 21 дня',hint:'История за '+period+'. По сохранённым остаткам каждого дня и продажам за предыдущие 30 дней. Используются текущие связи товаров и коэффициенты упаковки; дни без источников пропущены.'});
 }
 if(can('finance.read')){
  const value=report?.margin,known=value?.value??value?.known,partial=value?.value==null&&value?.known!=null;
  const share=value?.cost_missing_revenue_share!=null?number(value.cost_missing_revenue_share)+' % выручки':'покрытие '+(value?.cost_coverage??'неизвестно')+' % выручки';
  items.push({label:'Маржа',help:{id:'workspace-today-metrics.23015c41',context:{value:known,unit:'percent',since:report?.since,until:report?.until,source:'WB и Ozon · загруженная история',complete:value?.complete}} as const,value:shown(known==null?undefined:percent(Number(known))),icon:Percent,href:report?'/finance/structure?from='+report.since+'&to='+report.until:'/finance/structure',delta:delta(value?.delta,'п. п.'),deltaTone:Number(value?.delta)>=0?'success':'danger',trend:trend(value?.daily),note:failed??(wait?undefined:partial?(value?.cost_missing_count===0?'Неполная: источники загружены не полностью':`Неполная · ${value?.cost_missing_count??'часть'} без себестоимости`):value?.value==null?'Нужны полные расходы и себестоимость':'Прибыль / выручка'),hint:period+'. Ежедневная маржа рассчитывается только по полным источникам и указанной себестоимости. '+(partial&&value?.cost_missing_count!==0?'Без себестоимости — '+share+'. ':'')+(value?.gaps?.map(gap=>gap.title).join('; ')??'')});
 }
 if(!items.length)return null;
 return <div className={styles.metrics}><div className={styles.metricsHead}><h2>Показатели за 30 закрытых дней</h2>{report&&<span>{period}</span>}</div><KpiRow items={items} label="Показатели за 30 дней" help={{id:'workspace-today-metrics.block',context:responseHelpContext(report)}}/>{query.error&&<p className={styles.note}>Не удалось обновить показатели. <button className="fat-link-button" onClick={()=>void query.refetch()}>Повторить</button></p>}</div>;
}
