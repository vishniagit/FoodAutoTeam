'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,LineChart,Line,XAxis,YAxis,Tooltip,CartesianGrid,Legend} from 'recharts';
import {api} from '../../lib/api';
import {money,number,percent} from '../../lib/format';
import {Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download,decimal} from '../../lib/csv';
type Scheme={units:number;logistics_unit:string|null};
export type Shares={units:number;returns:number;revenue:string;price:string|null;commission:string;commission_pct:number|null;logistics:string;logistics_pct:number|null;logistics_unit:string|null;other:string;other_pct:number|null;payout:string;payout_pct:number|null;payout_unit:string|null};
export type FeeItem=Shares&{id:string|null;code:string;name:string;photo_url:string|null;linked:boolean;schemes:Record<'fbo'|'fbs',Scheme>;fbs_diff:string|null;fbs_extra:string|null};
export type Week=Shares&{start:string;end:string};
export type OzonFees={connected:boolean;complete:boolean;since:string;until:string;days:number;min_units:number;total:Shares&{schemes:Record<'fbo'|'fbs',Scheme>};
 lines:{key:string;label:string;amount:string;pct:number|null}[];shared:string;fbs:{products:number;extra:string};weeks:Week[];trend:{weeks:number;first:number;last:number;change:number}|null;items:FeeItem[]};
const day=(v:string)=>v.slice(8,10)+'.'+v.slice(5,7);
/** Products where delivery from the seller's warehouse costs more in Ozon fees, the costliest first. */
export const dearer=(items:FeeItem[])=>items.filter(i=>Number(i.fbs_extra)>0).sort((a,b)=>Number(b.fbs_extra)-Number(a.fbs_extra));
/** Logistics per unit by scheme, in words; only schemes that sold. */
export function schemeNote(i:Pick<FeeItem,'schemes'>){return (['fbs','fbo'] as const).filter(k=>i.schemes[k].units>0&&i.schemes[k].logistics_unit!==null).map(k=>`${k.toUpperCase()} ${money(i.schemes[k].logistics_unit)}`).join(' · ');}
/** Whether Ozon's commission share moved, in words; under half a point is no change. */
export function trendNote(t:OzonFees['trend']){if(!t)return null;const moved=Math.abs(t.change)>=0.5;
 return moved?`Комиссия ${t.change>0?'выросла':'снизилась'}: ${percent(t.first)} выручки в первые ${t.weeks} недели против ${percent(t.last)} в последние ${t.weeks} — ${t.change>0?'+':'−'}${number(Math.abs(t.change))}\u00a0п.\u00a0п.`:`Комиссия почти не менялась: ${percent(t.first)} выручки в первые ${t.weeks} недели и ${percent(t.last)} в последние ${t.weeks}.`;}
/** The list as CSV rows. */
export function feesRows(items:FeeItem[]){return [['Артикул','Товар','Продано, шт.','Цена за шт., ₽','Выручка, ₽','Комиссия, ₽','Комиссия, %','Логистика, ₽','Логистика за шт., ₽','Логистика FBS за шт., ₽','Логистика FBO за шт., ₽','Прочее, ₽','К выплате, ₽','К выплате, %'],
 ...items.map(i=>[i.code,i.name,String(i.units),i.price??'',i.revenue,i.commission,i.commission_pct===null?'':decimal(i.commission_pct),i.logistics,i.logistics_unit??'',i.schemes.fbs.logistics_unit??'',i.schemes.fbo.logistics_unit??'',i.other,i.payout,i.payout_pct===null?'':decimal(i.payout_pct)])];}
/** What Ozon keeps from sales: commission, logistics and other fees, by product and by week. */
export function OzonFeesPage(){const user=useSession(),path=usePathname();const [only,setOnly]=useState(false);
 const query=useQuery({queryKey:['finance-ozon-fees'],queryFn:()=>api<OzonFees>('/v2/finance/ozon-fees')});
 const tabs=routes.filter(i=>(i.href==='/finance'||i.href.startsWith('/finance/'))&&allowed(i,user.permissions)).map(i=>i.href==='/finance'?{...i,label:'Прибыль'}:i);
 const header=<EntityHeader title="Удержания Ozon" description="Сколько Ozon оставляет себе с продаж: комиссия, логистика и прочие услуги"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,t=d.total;
 if(!d.connected||!Number(t.revenue))return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Начислений Ozon нет" description={d.connected?`За последние ${d.days} дней продаж в начислениях Ozon нет.`:'Ozon не подключён — удержания берутся из его начислений.'} href="/settings/integrations" label="Подключения"/></>;
 const more=dearer(d.items),shown=only?more:d.items,trend=trendNote(d.trend);
 return <>{header}<Tabs active={path} items={tabs}/>
  {!d.complete&&<p className="fat-notice">Начисления за период загружены не полностью — суммы могут быть меньше фактических.</p>}
  <div className="fat-kpis">
   <article className="fat-kpi"><span>Продажи по цене продавца</span><strong>{money(t.revenue)}</strong><small>{number(t.units)} шт. за {d.days} дней · {money(t.price)} за шт.</small></article>
   <article className="fat-kpi"><span>Комиссия</span><strong>{percent(t.commission_pct)}</strong><small>{money(t.commission)} выручки</small></article>
   <article className="fat-kpi"><span>Логистика</span><strong>{money(t.logistics_unit)} за шт.</strong><small>{percent(t.logistics_pct)} выручки · {schemeNote(t)}</small></article>
   <article className="fat-kpi"><span>Прочие удержания</span><strong>{percent(t.other_pct)}</strong><small>{money(t.other)}: эквайринг, хранение, реклама, сервисы</small></article>
   <article className="fat-kpi"><span>К выплате</span><strong>{percent(t.payout_pct)}</strong><small>{money(t.payout)} · {money(t.payout_unit)} за шт.</small></article>
  </div>
  <section className="fat-panel"><h2>Доля удержаний по неделям</h2>{trend&&<p className={d.trend&&d.trend.change>=0.5?'fat-negative':'fat-muted'}>{trend}</p>}
   {d.weeks.length>1&&<div className="fat-chart fat-chart-small"><ResponsiveContainer width="100%" height="100%"><LineChart data={d.weeks.map(w=>({week:day(w.start),commission:w.commission_pct,logistics:w.logistics_pct,other:w.other_pct}))} margin={{left:0,right:8,top:8,bottom:0}}>
    <CartesianGrid vertical={false} stroke="#ebe8f2"/><XAxis dataKey="week" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={40} tickFormatter={(v:number)=>v+' %'}/>
    <Tooltip formatter={(v)=>percent(Number(v))} labelFormatter={(l)=>'Неделя с '+String(l)}/><Legend formatter={(v:string)=><span style={{color:'#4a4458'}}>{v}</span>}/>
    <Line dataKey="commission" name="Комиссия" stroke="#5b44c2" strokeWidth={2} dot={false}/><Line dataKey="logistics" name="Логистика" stroke="#d9a441" strokeWidth={2} dot={false}/><Line dataKey="other" name="Прочее" stroke="#469a88" strokeWidth={2} dot={false}/></LineChart></ResponsiveContainer></div>}
   <details><summary>Из чего удержания за {d.days} дней</summary><div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Удержания по статьям"><table className="fat-table"><thead><tr><th>Статья</th><th className="fat-num">Сумма</th><th className="fat-num">Доля выручки</th></tr></thead>
    <tbody>{d.lines.map(l=><tr key={l.key}><td>{l.label}</td><td className="fat-num" data-label="Сумма">{money(Number(l.amount)>0?l.amount:-Number(l.amount))}{Number(l.amount)>0?' в вашу пользу':''}</td><td className="fat-num" data-label="Доля выручки">{percent(l.pct===null?null:Math.abs(l.pct))}</td></tr>)}</tbody></table></div>
    {Number(d.shared)>0&&<p className="fat-muted">{money(d.shared)} из них не относятся к конкретному товару — подписки, продвижение магазина и т. п.; в таблице товаров их нет.</p>}</details></section>
  {more.length>0&&<section className="fat-panel"><h2>Своим складом дороже</h2><p>Сравнили товары, проданные и со своего склада (FBS), и со склада Ozon (FBO): у {number(more.length)} из {number(d.fbs.products)} доставка со своего склада обходится дороже — за {d.days} дней это {money(d.fbs.extra)} лишних удержаний Ozon.</p>
   <ul className="fat-list fat-compact">{more.slice(0,5).map(i=><li key={i.id??i.code}>{i.id?<Link className="fat-link" href={'/products/'+i.id}>{i.name}</Link>:<span>{i.name}</span>}<small>{schemeNote(i)} за шт.; со своего склада {number(i.schemes.fbs.units)} шт. — {money(i.fbs_extra)}</small></li>)}</ul>
   <p className="fat-muted">Сравнены товары, у которых по каждой схеме продано от {d.min_units} шт. В сумме только удержания Ozon: нет ваших затрат на упаковку и отвоз заказов для FBS, на поставку на склады Ozon и хранение там для FBO.</p></section>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Товары · {shown.length}</h2><div className="fat-row">
    {more.length>0&&<div className="fat-chips" role="group" aria-label="Отбор"><button className="fat-control" aria-pressed={!only} onClick={()=>setOnly(false)}>Все</button><button className="fat-control" aria-pressed={only} onClick={()=>setOnly(true)}>FBS дороже · {more.length}</button></div>}
    <Button variant="secondary" onClick={()=>download('ozon-fees.csv',feesRows(shown))}>Скачать CSV</Button></div></div>
   <div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Удержания Ozon по товарам"><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th className="fat-num">Продано</th><th className="fat-num">Цена за шт.</th><th className="fat-num">Комиссия</th><th className="fat-num">Логистика за шт.</th><th className="fat-num">Прочее</th><th className="fat-num">К выплате</th></tr></thead>
   <tbody>{shown.map(i=><tr key={i.id??i.code}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div>{i.id?<Link className="fat-link" href={'/products/'+i.id+'/sales'}>{i.name}</Link>:<span>{i.name}</span>}<small>{i.code}</small></div></div></td>
    <td className="fat-num" data-label="Продано">{number(i.units)} шт.{i.returns>0&&<><br/><small className="fat-muted">возвратов {number(i.returns)}</small></>}</td>
    <td className="fat-num" data-label="Цена за шт.">{money(i.price)}</td><td className="fat-num" data-label="Комиссия">{percent(i.commission_pct)}</td>
    <td className="fat-num" data-label="Логистика за шт.">{money(i.logistics_unit)}{schemeNote(i).includes('·')&&<><br/><small className="fat-muted">{schemeNote(i)}</small></>}</td>
    <td className="fat-num" data-label="Прочее">{money(i.other)}</td><td className="fat-num" data-label="К выплате"><strong>{percent(i.payout_pct)}</strong><br/><small className="fat-muted">{money(i.payout_unit)} за шт.</small></td></tr>)}</tbody></table></div></section>
  <p className="fat-muted fat-footnote">По начислениям Ozon с {day(d.since)} по {day(d.until)}. Выручка — по цене продавца: скидки, которые Ozon даёт покупателю за свой счёт, её не уменьшают. «Логистика за шт.» — вся логистика товара (доставка, обратная логистика, возвраты), делённая на проданные штуки; по схемам FBS и FBO — только доставка заказов. Себестоимости здесь нет: прибыль — на экране «Прибыль».</p>
 </>;}
