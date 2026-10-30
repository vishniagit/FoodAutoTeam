'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useSearchParams,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {marketplaceProvider} from '../../lib/marketplaceContext';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Badge,Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download} from '../../lib/csv';
import {DateRangeForm} from '../../ui/DateRangeForm';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {TrendsChart} from './TrendsChart';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
import styles from './Trends.module.css';
export type TrendStatus='stopped'|'down'|'up'|'new'|'steady'|'few';
export type TrendChannel={provider:'wb'|'ozon'|'ym';name:string;before:number;after:number;change:number|null;status:TrendStatus;stock:number|null;days:number|null;out:boolean};
export type TrendItem={id:string;code:string;name:string;photo_url:string|null;status:TrendStatus;units:number[];before:number;after:number;change:number|null;revenue_before:string;revenue_after:string;channels:TrendChannel[];short:boolean;out_of_stock:boolean};
export type Trends={previous?:{since:string;until:string};days?:number;stop_days?:number;complete?:boolean;previous_complete?:boolean;active_only?:boolean;providers?:{key:string;name:string;complete:boolean;previous_complete:boolean}[];timeline?:{day:string;values:Record<string,{units:number|null;revenue:string|null}>}[];since:string;until:string;weeks:string[];half:number;step:number;min_units:number;short_days:number;statuses:{key:TrendStatus;name:string;count:number}[];short:number;items:TrendItem[]};
export const TONE:Record<TrendStatus,string>={stopped:'error',down:'warning',up:'success',new:'info',steady:'neutral',few:'neutral'};
const MAIN:TrendStatus[]=['stopped','down','up','new'];
/** A change in percent with a true minus; none for a product that did not sell before. */
export const signed=(v:number|null)=>v===null?'новый':(v>0?'+':v<0?'−':'')+number(Math.abs(v))+'\u00a0%';
/** Stock on each marketplace's warehouses now, in words. */
export const stockLine=(i:Pick<TrendItem,'channels'>)=>i.channels.filter(c=>c.stock!==null).map(c=>`${c.name} ${number(c.stock)} шт.`).join(' · ')||'—';
/** What to check first: stock that ran out, or stock that will not last at the new pace. */
export function trendNote(i:Pick<TrendItem,'status'|'channels'|'short'|'out_of_stock'>,shortDays=21){
 if(i.out_of_stock)return 'Закончился на складах '+i.channels.filter(c=>c.out&&c.before>c.after).map(c=>c.name).join(' и ')+' — продажи оттуда остановились';
 if(i.short)return i.channels.filter(c=>c.days!==null&&c.days<shortDays).map(c=>c.days?`${c.name}: запаса на складах хватит на ${number(c.days)} дн. при новом темпе`:`${c.name}: на складах ${number(c.stock)} шт. — меньше чем на день при новом темпе`).join('; ');
 if(i.status==='stopped')return 'Запас на складах площадок есть — проверьте карточку, цену и продажи со своего склада';
 return '';}
/** Weekly units as small bars; the earlier half lighter. */
function Spark({units,half}:{units:number[];half:number}){const top=Math.max(1,...units);
 return <svg width={84} height={24} viewBox={'0 0 '+Math.max(1,units.length*7)+' 24'} role="img" aria-label={'По интервалам: '+units.join(', ')}>{units.map((u,k)=><rect key={k} x={k*7} y={24-Math.max(1,Math.round(u*22/top))} width={5} height={Math.max(1,Math.round(u*22/top))} rx={1} fill={k<half?'var(--chart-1-soft)':'var(--chart-1)'}/>)}</svg>;}
/** The list as CSV rows. */
export function trendRows(items:TrendItem[],weeks:string[],names:Record<string,string>){return [['Артикул','Товар','Динамика',...weeks.map(w=>'Интервал с '+w),'Предыдущий период, шт.','Выбранный период, шт.','Изменение, %','Запас на складах площадок','Что проверить'],
 ...items.map(i=>[i.code,i.name,names[i.status],...i.units.map(String),String(i.before),String(i.after),i.change===null?'':String(i.change),stockLine(i),trendNote(i)])];}
/** Table columns; change sorts products that did not sell before above the growth. */
function trendColumns(d:Trends,names:Record<TrendStatus,string>):ColumnDef<TrendItem>[]{return [
 {id:'name',header:'Товар',accessorFn:i=>`${i.name} ${i.code}`,meta:{help:{id:'sales-trends.638867d5'}},cell:({row:{original:i}})=>{const note=trendNote(i,d.short_days);return <div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+encodeURIComponent(i.id)+'/sales?'+new URLSearchParams({from:d.since,to:d.until})}>{i.name}</Link><small><Badge tone={TONE[i.status]}>{names[i.status]}</Badge>{note&&<> {note}</>}</small></div></div>;}},
 {id:'units',header:'По интервалам',enableSorting:false,enableGlobalFilter:false,meta:{help:{id:'sales-trends.d61ce25c'},csv:i=>i.units.join(' ')},cell:({row:{original:i}})=><Spark units={i.units} half={d.half}/>},
 {id:'before',header:'Предыдущий период',accessorKey:'before',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-trends.4c4d30f4'}},cell:({row:{original:i}})=><>{number(i.before)} шт.<br/><small className="fat-muted">{money(i.revenue_before)}</small></>},
 {id:'after',header:'Выбранный период',accessorKey:'after',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-trends.be7d6215'}},cell:({row:{original:i}})=><>{number(i.after)} шт.<br/><small className="fat-muted">{money(i.revenue_after)}</small></>},
 {id:'change',header:'Изменение',accessorFn:i=>i.change??Infinity,enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-trends.8ed60891'}},cell:({row:{original:i}})=><><strong className={i.change!==null&&i.change<0?'fat-negative':undefined}>{signed(i.change)}</strong>{i.channels.length>1&&<><br/><small className="fat-muted">{i.channels.map(c=>`${c.name} ${signed(c.change)}`).join(' · ')}</small></>}</>},
 {id:'stock',header:'Запас на складах',accessorFn:i=>stockLine(i),enableSorting:false,enableGlobalFilter:false,meta:{help:{id:'sales-trends.462a2154'}}},
];}
/** Products growing, falling, new or no longer selling: the last 4 weeks against the 4 before. */
export function SalesTrends(){const user=useSession(),path=usePathname(),params=useSearchParams(),router=useRouter();const [shown,setShown]=useState<TrendStatus|'main'|'all'>('main');
 const dates=new URLSearchParams();const provider=marketplaceProvider(params);if(provider!=='all')dates.set('provider',provider);if(params?.get('from'))dates.set('since',params.get('from')!);if(params?.get('to'))dates.set('until',params.get('to')!);
 const dateQuery=dates.toString(),query=useQuery({queryKey:['sales-trends',user.tenant_id,user.id,user.roles,user.permissions,dateQuery],queryFn:()=>api<Trends>('/v2/sales/trends'+(dateQuery?'?'+dateQuery:''))});
 const filtered=(query.data?.items??[]).filter(i=>shown==='all'||(shown==='main'?MAIN.includes(i.status):i.status===shown));
 const applyPeriod=(since:string,until:string)=>{const next=new URLSearchParams(params?.toString()??'');next.set('from',since);next.set('to',until);next.delete('period');router.push((path??'/sales/trends')+'?'+next.toString(),{scroll:false});};
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Динамика продаж" description="Продажи активных товаров: выбранный период против предыдущего периода такой же длины"/>;
 const range=<details className={styles.custom}><summary>Свои даты</summary><DateRangeForm since={params?.get('from')??query.data?.since??''} until={params?.get('to')??query.data?.until??''} max={new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'})} pending={query.isFetching} onApply={applyPeriod}/></details>;
 const top=<>{header}<Tabs active={path} items={tabs}/></>;
 if(query.isPending)return <>{top}{range}<Skeleton/></>;
 if(query.error||!query.data)return <>{top}{range}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.items.length)return <>{top}{range}<EmptyState title="Продаж активных товаров за выбранные периоды нет" description="Продажи WB и Ozon не загружены или товары не связаны с карточками площадок." href="/settings/integrations" label="Подключения"/></>;
 const names=Object.fromEntries(d.statuses.map(s=>[s.key,s.name])) as Record<TrendStatus,string>,count=Object.fromEntries(d.statuses.map(s=>[s.key,s.count])) as Record<TrendStatus,number>;
 const list=filtered,short=d.items.filter(i=>i.short);
 const NOTE:Record<string,string>={stopped:`в последние ${d.stop_days??14} дней периода — ни одной продажи`,down:`продажи упали на ${d.step} % и больше`,up:`продажи выросли на ${d.step} % и больше`,new:'не продавались, теперь продаются'};
 return <>{top}
  <div className={styles.period}><p className="fat-muted">Период: {d.since} — {d.until}{d.previous&&<> · сравнение: {d.previous.since} — {d.previous.until}</>}{(d.complete===false||d.previous_complete===false)&&<> · <strong>загружен не полностью — динамика предварительная</strong></>}</p>{range}</div>
  <KpiRow items={MAIN.map(k=>({label:names[k],value:k==='stopped'&&count[k]?<span className="fat-negative">{number(count[k])}</span>:number(count[k]),note:NOTE[k]}))} help={{id:'sales-trends.block',context:responseHelpContext(d)}}/>
  <TrendsChart data={d}/>
  {short.length>0&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-trends.f9b31857'}}>Растут быстрее запаса</HelpHeading><p>Продажи выросли, а запаса на складах площадок при темпе последних {d.stop_days??14} дней выбранного периода хватит меньше чем на {d.short_days} дней. Проверьте, есть ли товар на своём складе и в пути.</p>
   <ul className="fat-list fat-compact">{short.slice(0,5).map(i=><li key={i.id}><Link className="fat-link" href={'/products/'+i.id+'/stock'}>{i.name}</Link><small>{signed(i.change)} · {trendNote(i,d.short_days)}</small></li>)}</ul>
   <p><Link className="fat-link" href="/supply/ozon">Распределение Ozon по регионам →</Link> <Link className="fat-link" href="/supply/wb">Запас на складах WB →</Link></p></section>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-trends.5179979d'}}>Товары · {list.length}</HelpHeading><div className="fat-row">
    <div className="fat-chips" role="group" aria-label="Динамика"><button className="fat-control" aria-pressed={shown==='main'} onClick={()=>setShown('main')}>Заметные</button>{MAIN.filter(k=>count[k]).map(k=><button key={k} className="fat-control" aria-pressed={shown===k} onClick={()=>setShown(k)}>{names[k]} · {count[k]}</button>)}<button className="fat-control" aria-pressed={shown==='all'} onClick={()=>setShown('all')}>Все активные · {d.items.length}</button></div>
    <Button variant="secondary" onClick={()=>download('sales-trends-'+d.since+'-'+d.until+'.csv',trendRows(list,d.weeks,names))}>Скачать CSV</Button></div></div>
   {list.length?<DataTable data={list} columns={trendColumns(d,names)} label="Динамика по товарам" stickyColumn="name" cards="sales" search="Товар или артикул"/>
   :<p className="fat-muted fat-pad">Под этот отбор товаров нет.</p>}</section>
  <p className="fat-muted fat-footnote">Показаны только активные товары. «Растёт» и «Падает» — изменение на {d.step} % и больше между равными периодами, от {d.min_units} проданных штук суммарно. Малые столбики — интервалы до 7 дней; граница разделяет периоды. Выручка по цене продавца, без вычета возвратов. Запас — сейчас, на складах площадки; его темп оценивается по последним {d.stop_days??14} дням выбранного периода. Акции, реклама и наличие также влияют на продажи.</p>
 </>;}
