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
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
export type Place={name:string;short?:string;area?:string;units:number;returns:number;revenue:string;previous_units:number;share:number};
export type Geo={days:number;since:string;until:string;product:{id:string;code:string;name:string}|null;connected:boolean;complete?:boolean;units?:number;returns?:number;revenue?:string;previous_units?:number;abroad?:number;
 shipped?:{seller:number;wb:number;other:number};countries?:Place[];okrugs?:Place[];regions?:Place[];region_count?:number};
const PERIODS=[7,30,90];
/** Share of units, in words: under one percent is not shown as zero. */
export function part(value:number,total:number){if(!total||!value)return '—';const p=value*100/total;return p<1?'меньше 1 %':Math.round(p)+' %';}
/** The places that bring most of the units: the smallest set of top rows that reaches the share. */
export function core(places:Place[],share=50){let sum=0;const out:Place[]=[];for(const p of places){if(sum>=share)break;out.push(p);sum+=p.share;}return out;}
function Table({rows,total,first,area}:{rows:Place[];total:number;first:string;area?:boolean}){
 return <div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label={first}><table className="fat-table fat-sales"><thead><tr><th>{first}</th>{area&&<th>Округ<ContextHelp help={{id:'sales-geo.1803c328'}}/></th>}<th className="fat-num">Продано, шт.<ContextHelp help={{id:'sales-geo.b3c7955d'}}/></th><th className="fat-num">Доля<ContextHelp help={{id:'sales-geo.4afa2a08'}}/></th><th className="fat-num">К прошлому периоду<ContextHelp help={{id:'sales-geo.07a7ef92'}}/></th><th className="fat-num">Выручка<ContextHelp help={{id:'sales-geo.84a44d44'}}/></th><th className="fat-num">Возвраты<ContextHelp help={{id:'sales-geo.74a7af05'}}/></th></tr></thead>
  <tbody>{rows.map(r=><tr key={r.name}><td>{r.short??r.name}</td>{area&&<td data-label="Округ">{r.area||'—'}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-geo.1803c328'}}/></span></td>}<td className="fat-num" data-label="Продано, шт.">{number(r.units)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-geo.b3c7955d'}}/></span></td>
   <td className="fat-num" data-label="Доля"><span className={styles.meter} aria-hidden="true"><i style={{width:Math.min(100,r.share)+'%'}}/></span> {part(r.units,total)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-geo.4afa2a08'}}/></span></td>
   <td className="fat-num" data-label="К прошлому периоду"><Delta value={change(r.units,r.previous_units)}/><span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-geo.07a7ef92'}}/></span></td><td className="fat-num" data-label="Выручка">{money(r.revenue)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-geo.84a44d44'}}/></span></td><td className="fat-num" data-label="Возвраты">{r.returns?number(r.returns):'—'}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-geo.74a7af05'}}/></span></td></tr>)}</tbody></table></div>;}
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
  {!d.complete&&<p className="fat-notice">За часть дней Wildberries ещё не прислал продажи — цифры вырастут после загрузки.</p>}
  <KpiRow items={[
   {label:`Продано за ${d.days} дней`,value:number(units)+' шт.',note:<><Delta value={change(units,d.previous_units??0)}/> к прошлым {d.days} дням</>},
   {label:'Регионов с покупками',help:{id:'sales-geo.43746757'} as const,value:number(d.region_count??0),note:<>половину продаж дают {top.length===1?'один регион':`${top.length} ${top.length<5?'региона':'регионов'}`}: {top.map(r=>r.name).join(', ')}</>},
   {label:'За пределами России',help:{id:'sales-geo.8ee068eb'} as const,value:part(d.abroad??0,units),note:number(d.abroad??0)+' шт.'+((d.countries?.length??0)>1?' · '+d.countries!.filter(c=>c.name!=='Россия').slice(0,3).map(c=>c.name).join(', '):'')},
   {label:'Отгружено со своего склада',help:{id:'sales-geo.ed68493c'} as const,value:part(ship.seller,shipped),note:`${number(ship.seller)} шт. своим складом · ${number(ship.wb)} шт. со складов WB`},
  ]} help={{id:'sales-geo.block',context:responseHelpContext(d)}}/>
  <section className="fat-panel fat-flush" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-geo.231b3f51'}}>Федеральные округа</HelpHeading><Button variant="secondary" onClick={()=>download(`geo-wb-${d.since}-${d.until}${d.product?'-'+d.product.code:''}.csv`,geoRows(d))}>Скачать CSV</Button></div><Table rows={d.okrugs??[]} total={units} first="Округ"/></section>
  <section className="fat-panel fat-flush" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-geo.f9041702'}}>Регионы{(d.region_count??0)>30?' · первые 30 из '+d.region_count:''}</HelpHeading></div><Table rows={d.regions??[]} total={units} first="Регион" area/></section>
  {(d.countries?.length??0)>1&&<section className="fat-panel fat-flush" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-geo.eaa46ff4'}}>Страны</HelpHeading></div><Table rows={d.countries!} total={units} first="Страна"/></section>}
  <p className="fat-muted fat-footnote">По отчёту Wildberries о продажах с {d.since} по {d.until}: регион — куда доставлен заказ. Ozon не передаёт регион покупателя, поэтому его продаж здесь нет. Возвраты уменьшают выручку; сравнение — с таким же числом дней до начала периода.</p>
 </>;}
