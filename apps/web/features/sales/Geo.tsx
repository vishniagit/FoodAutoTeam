'use client';
import Link from 'next/link';
import {usePathname,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {change,Delta} from './Sales';
import styles from './Geo.module.css';
import {download} from '../../lib/csv';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
export type Place={name:string;short?:string;area?:string;units:number;returns:number;revenue:string;previous_units:number;share:number};
export type Geo={days:number;since:string;until:string;product:{id:string;code:string;name:string}|null;connected:boolean;complete?:boolean;units?:number;returns?:number;revenue?:string;previous_units?:number;abroad?:number;
 shipped?:{seller:number;wb:number;other:number};countries?:Place[];okrugs?:Place[];regions?:Place[];region_count?:number};
const PERIODS=[7,30,90];
/** Share of units, in words: under one percent is not shown as zero. */
export function part(value:number,total:number){if(!total||!value)return '—';const p=value*100/total;return p<1?'меньше 1 %':Math.round(p)+' %';}
/** The places that bring most of the units: the smallest set of top rows that reaches the share. */
export function core(places:Place[],share=50){let sum=0;const out:Place[]=[];for(const p of places){if(sum>=share)break;out.push(p);sum+=p.share;}return out;}
/** Places in the API order (most units first). The API sends the top 30 regions, so no search over them. */
function Table({rows,total,first,area}:{rows:Place[];total:number;first:string;area?:boolean}){
 const columns:ColumnDef<Place>[]=[
  {id:'name',header:first,accessorFn:r=>r.short??r.name,cell:({row:{original:r}})=>r.short??r.name},
  ...(area?[{id:'area',header:'Округ',accessorFn:(r:Place)=>r.area??'',meta:{help:{id:'sales-geo.1803c328'}},cell:({row:{original:r}}:{row:{original:Place}})=>r.area||'—'} satisfies ColumnDef<Place>]:[]),
  {id:'units',header:'Продано, шт.',accessorKey:'units',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-geo.b3c7955d'}},cell:({row:{original:r}})=>number(r.units)},
  {id:'share',header:'Доля',accessorKey:'share',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-geo.4afa2a08'}},cell:({row:{original:r}})=><><span className={styles.meter} aria-hidden="true"><i style={{width:Math.min(100,r.share)+'%'}}/></span> {part(r.units,total)}</>},
  {id:'change',header:'К прошлому периоду',accessorFn:r=>change(r.units,r.previous_units)??-Infinity,enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-geo.07a7ef92'}},cell:({row:{original:r}})=><Delta value={change(r.units,r.previous_units)}/>},
  {id:'revenue',header:'Выручка',accessorFn:r=>Number(r.revenue),enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-geo.84a44d44'}},cell:({row:{original:r}})=>money(r.revenue)},
  {id:'returns',header:'Возвраты',accessorKey:'returns',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-geo.74a7af05'}},cell:({row:{original:r}})=>r.returns?number(r.returns):'—'},
 ];
 return <DataTable data={rows} columns={columns} label={first} stickyColumn="name" cards="sales"/>;}
/** All places as CSV rows: districts, regions and countries in one sheet. */
export function geoRows(d:Geo){const line=(kind:string,r:Place)=>[kind,r.name,r.area??'',String(r.units),String(r.previous_units),String(r.share).replace('.',','),r.revenue.replace('.',','),String(r.returns)];
 return [['Уровень','Место','Округ','Продано, шт.','Продано в прошлом периоде, шт.','Доля, %','Выручка, ₽','Возвраты, шт.'],...(d.okrugs??[]).map(r=>line('Округ',r)),...(d.regions??[]).map(r=>line('Регион',r)),...(d.countries??[]).map(r=>line('Страна',r))];}
/** Where Wildberries buyers are: countries, federal districts and regions, and which warehouse shipped. */
export function SalesGeo({period:asked,sku}:{period?:string;sku?:string}){const user=useSession(),path=usePathname(),router=useRouter();
 const days=PERIODS.includes(Number(asked))?Number(asked):30;
 const query=useQuery({queryKey:['sales-geo',days,sku??''],queryFn:()=>api<Geo>('/v2/sales/geo?days='+days+(sku?'&sku='+encodeURIComponent(sku):''))});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="География продаж" description="Где живут покупатели Wildberries: страны, федеральные округа и регионы"/>;
 const chips=<div className="fat-chips" role="group" aria-label="Период">{PERIODS.map(p=><button key={p} className="fat-control" aria-pressed={p===days} onClick={()=>router.replace(path+'?days='+p+(sku?'&sku='+encodeURIComponent(sku):''))}>{p} дней</button>)}</div>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/>{chips}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/>{chips}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 const product=d.product&&<p className="fat-notice">Только товар <Link className="fat-link" href={'/products/'+d.product.id}>{d.product.name}</Link> · <Link className="fat-link" href={path+'?days='+days}>все товары</Link></p>;
 if(!d.connected)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Wildberries не подключён" description="Регион покупателя есть только в отчёте о продажах Wildberries. Подключите кабинет, и здесь появится география." href="/settings/integrations" label="Подключения"/></>;
 if(!d.units)return <>{header}<Tabs active={path} items={tabs}/>{chips}{product}<EmptyState title="Продаж на Wildberries за период нет" description={d.product?'Этот товар не продавался на Wildberries за выбранные дни.':'Wildberries не прислал продаж за выбранные дни.'}/></>;
 const units=d.units??0,ship=d.shipped!,shipped=ship.seller+ship.wb+ship.other,top=core(d.regions??[]);
 return <>{header}<Tabs active={path} items={tabs}/>{chips}{product}
  {!d.complete&&<p className="fat-muted">За часть дней Wildberries ещё не прислал продажи — цифры вырастут после загрузки.</p>}
  <KpiRow items={[
   {label:`Продано за ${d.days} дней`,value:number(units)+' шт.',note:<><Delta value={change(units,d.previous_units??0)}/> к прошлым {d.days} дням</>},
   {label:'Регионов с покупками',help:{id:'sales-geo.43746757'} as const,value:number(d.region_count??0),note:<span title={top.map(r=>r.name).join(', ')}>половину продаж дают {top.length===1?'один регион':`${top.length} ${top.length<5?'региона':'регионов'}`}: {top.slice(0,2).map(r=>r.short??r.name).join(', ')}{top.length>2?' и др.':''}</span>},
   {label:'За пределами России',help:{id:'sales-geo.8ee068eb'} as const,value:part(d.abroad??0,units),note:number(d.abroad??0)+' шт.'+((d.countries?.length??0)>1?' · '+d.countries!.filter(c=>c.name!=='Россия').slice(0,3).map(c=>c.name).join(', '):'')},
   {label:'Отгружено со своего склада',help:{id:'sales-geo.ed68493c'} as const,value:part(ship.seller,shipped),note:`${number(ship.seller)} шт. своим складом · ${number(ship.wb)} шт. со складов WB`},
  ]} help={{id:'sales-geo.block',context:responseHelpContext(d)}}/>
  <section className="fat-panel fat-flush" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-geo.231b3f51'}}>Федеральные округа</HelpHeading><Button variant="secondary" onClick={()=>download(`geo-wb-${d.since}-${d.until}${d.product?'-'+d.product.code:''}.csv`,geoRows(d))}>Скачать CSV</Button></div><Table rows={d.okrugs??[]} total={units} first="Округ"/></section>
  <section className="fat-panel fat-flush" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-geo.f9041702'}}>Регионы{(d.region_count??0)>30?' · первые 30 из '+d.region_count:''}</HelpHeading></div><Table rows={d.regions??[]} total={units} first="Регион" area/></section>
  {(d.countries?.length??0)>1&&<section className="fat-panel fat-flush" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-geo.eaa46ff4'}}>Страны</HelpHeading></div><Table rows={d.countries!} total={units} first="Страна"/></section>}
  <p className="fat-muted fat-footnote">По отчёту Wildberries о продажах с {d.since} по {d.until}: регион — куда доставлен заказ. Ozon не передаёт регион покупателя, поэтому его продаж здесь нет. Возвраты уменьшают выручку; сравнение — с таким же числом дней до начала периода.</p>
 </>;}
