'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Badge,Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download} from '../../lib/csv';
export type TrendStatus='stopped'|'down'|'up'|'new'|'steady'|'few';
export type TrendChannel={provider:'wb'|'ozon';name:string;before:number;after:number;change:number|null;status:TrendStatus;stock:number|null;days:number|null;out:boolean};
export type TrendItem={id:string;code:string;name:string;photo_url:string|null;status:TrendStatus;units:number[];before:number;after:number;change:number|null;revenue_before:string;revenue_after:string;channels:TrendChannel[];short:boolean;out_of_stock:boolean};
export type Trends={since:string;until:string;weeks:string[];half:number;step:number;min_units:number;short_days:number;statuses:{key:TrendStatus;name:string;count:number}[];short:number;items:TrendItem[]};
export const TONE:Record<TrendStatus,string>={stopped:'error',down:'warning',up:'success',new:'info',steady:'neutral',few:'neutral'};
const MAIN:TrendStatus[]=['stopped','down','up','new'];
const day=(v:string)=>v.slice(8,10)+'.'+v.slice(5,7);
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
 return <svg width={units.length*7} height={24} role="img" aria-label={'По неделям: '+units.join(', ')}>{units.map((u,k)=><rect key={k} x={k*7} y={24-Math.max(1,Math.round(u*22/top))} width={5} height={Math.max(1,Math.round(u*22/top))} rx={1} fill={k<half?'#c7bfe8':'#5b44c2'}/>)}</svg>;}
/** The list as CSV rows. */
export function trendRows(items:TrendItem[],weeks:string[],names:Record<string,string>){return [['Артикул','Товар','Динамика',...weeks.map(w=>'Неделя с '+day(w)),'4 недели до, шт.','4 недели после, шт.','Изменение, %','Запас на складах площадок','Что проверить'],
 ...items.map(i=>[i.code,i.name,names[i.status],...i.units.map(String),String(i.before),String(i.after),i.change===null?'':String(i.change),stockLine(i),trendNote(i)])];}
/** Products growing, falling, new or no longer selling: the last 4 weeks against the 4 before. */
export function SalesTrends(){const user=useSession(),path=usePathname();const [shown,setShown]=useState<TrendStatus|'main'|'all'>('main');
 const query=useQuery({queryKey:['sales-trends'],queryFn:()=>api<Trends>('/v2/sales/trends')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Динамика продаж" description="Какие товары растут, падают, появились или перестали продаваться: последние 4 недели против 4 предыдущих"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.items.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Продаж за 8 недель нет" description="Продажи WB и Ozon не загружены или товары не связаны с карточками площадок." href="/settings/integrations" label="Подключения"/></>;
 const names=Object.fromEntries(d.statuses.map(s=>[s.key,s.name])) as Record<TrendStatus,string>,count=Object.fromEntries(d.statuses.map(s=>[s.key,s.count])) as Record<TrendStatus,number>;
 const list=d.items.filter(i=>shown==='all'||(shown==='main'?MAIN.includes(i.status):i.status===shown)),short=d.items.filter(i=>i.short);
 const NOTE:Record<string,string>={stopped:'продавались, а последние 2 недели — ни одной продажи',down:`продажи упали на ${d.step} % и больше`,up:`продажи выросли на ${d.step} % и больше`,new:'не продавались, теперь продаются'};
 return <>{header}<Tabs active={path} items={tabs}/>
  <div className="fat-kpis">{MAIN.map(k=><article key={k} className="fat-kpi"><span>{names[k]}</span><strong className={k==='stopped'&&count[k]?'fat-negative':undefined}>{number(count[k])}</strong><small>{NOTE[k]}</small></article>)}</div>
  {short.length>0&&<section className="fat-panel"><h2>Растут быстрее запаса</h2><p>Продажи выросли, а запаса на складах площадок при темпе последних 2 недель хватит меньше чем на {d.short_days} дней. Проверьте, есть ли товар на своём складе и в пути.</p>
   <ul className="fat-list fat-compact">{short.map(i=><li key={i.id}><Link className="fat-link" href={'/products/'+i.id+'/stock'}>{i.name}</Link><small>{signed(i.change)} · {trendNote(i,d.short_days)}</small></li>)}</ul>
   <p><Link className="fat-link" href="/supply/ozon">Распределение Ozon по регионам →</Link> <Link className="fat-link" href="/supply/wb">Запас на складах WB →</Link></p></section>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Товары · {list.length}</h2><div className="fat-row">
    <div className="fat-chips" role="group" aria-label="Динамика"><button className="fat-control" aria-pressed={shown==='main'} onClick={()=>setShown('main')}>Заметные</button>{MAIN.filter(k=>count[k]).map(k=><button key={k} className="fat-control" aria-pressed={shown===k} onClick={()=>setShown(k)}>{names[k]} · {count[k]}</button>)}<button className="fat-control" aria-pressed={shown==='all'} onClick={()=>setShown('all')}>Все · {d.items.length}</button></div>
    <Button variant="secondary" onClick={()=>download('sales-trends.csv',trendRows(list,d.weeks,names))}>Скачать CSV</Button></div></div>
   {list.length?<div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Динамика по товарам"><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th>По неделям</th><th className="fat-num">4 недели до</th><th className="fat-num">4 недели после</th><th className="fat-num">Изменение</th><th>Запас на складах</th></tr></thead>
   <tbody>{list.map(i=>{const note=trendNote(i,d.short_days);return <tr key={i.id}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+i.id+'/sales'}>{i.name}</Link><small><Badge tone={TONE[i.status]}>{names[i.status]}</Badge>{note&&<> {note}</>}</small></div></div></td>
    <td data-label="По неделям"><Spark units={i.units} half={d.half}/></td>
    <td className="fat-num" data-label="4 недели до">{number(i.before)} шт.<br/><small className="fat-muted">{money(i.revenue_before)}</small></td>
    <td className="fat-num" data-label="4 недели после">{number(i.after)} шт.<br/><small className="fat-muted">{money(i.revenue_after)}</small></td>
    <td className="fat-num" data-label="Изменение"><strong className={i.change!==null&&i.change<0?'fat-negative':undefined}>{signed(i.change)}</strong>{i.channels.length>1&&<><br/><small className="fat-muted">{i.channels.map(c=>`${c.name} ${signed(c.change)}`).join(' · ')}</small></>}</td>
    <td data-label="Запас на складах">{stockLine(i)}</td></tr>;})}</tbody></table></div>
   :<p className="fat-muted fat-pad">Под этот отбор товаров нет.</p>}</section>
  <p className="fat-muted fat-footnote">Проданные штуки по неделям с понедельника по воскресенье, с {day(d.since)} по {day(d.until)}, WB и Ozon вместе. «Растёт» и «Падает» — изменение на {d.step} % и больше за последние {d.half} недели против {d.half} предыдущих, от {d.min_units} шт. за 8 недель. Запас — сейчас, только на складах площадок: своего склада в системе нет. Динамику двигают и акции, реклама, сезон — это подсказка, а не вывод.</p>
 </>;}
