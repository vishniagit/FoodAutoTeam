'use client';
import styles from './Funnel.module.css';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useSearchParams,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Badge,Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,Select,KpiRow} from '../../ui';
import {PagedRows} from '../../ui/PagedRows';
import {SourceNotices,type MarketplaceSource} from './SourceNotices';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {change,Delta} from './Sales';
import {download,decimal} from '../../lib/csv';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
export type Step={openCount:number;cartCount:number;orderCount:number;orderSum:number;buyoutCount:number;to_cart:number|null;to_order:number|null;ready_hours?:number};
type Period={start:string;end:string}|null|undefined;
export type Flag='cart'|'order'|'delivery';
export type FunnelItem={id:string;code:string;name:string;photo_url:string|null;rating:number|null;now:Step;before:Step;flags:Flag[];causes:string[]};
export type Funnel={provider?:string;sources?:MarketplaceSource[];connected:boolean;period:{now:Period;before:Period}|null;min_opens:number;norm:{to_cart:number|null;to_order:number|null;ready_hours?:number|null};totals:{now:Step;before:Step};unlinked:number;items:FunnelItem[]};
export const FLAG:Record<Flag,{name:string;why:string}>={
 cart:{name:'Редко кладут в корзину',why:'Карточку открывают, но не выбирают: сравните цену, главное фото и отзывы с соседями в поиске.'},
 order:{name:'Редко заказывают из корзины',why:'Товар отложили, но не купили: проверьте цену со скидкой в корзине и срок доставки.'},
 delivery:{name:'Долгая доставка',why:'Заказ идёт до пункта выдачи заметно дольше обычного — часто это значит, что его везут со своего склада или с далёкого склада WB. Покупатель видит срок до заказа, и долгий срок отпугивает.'}};
const FILTERS:[string,string][]=[['','Все'],['cart',FLAG.cart.name],['order',FLAG.order.name],['delivery',FLAG.delivery.name],['worse','Хуже прошлой недели']];
/** Delivery time in words: 58 → «2 дн. 10 ч»; none when WB did not say. */
export function ready(hours?:number|null){if(!hours)return '—';const d=Math.floor(hours/24),h=hours%24;return (d?d+' дн.':'')+(d&&h?' ':'')+(h?h+' ч':'');}
/** A conversion, in Russian: 12.3 → «12,3 %»; none when there was nothing to convert. */
export const pct=(v:number|null)=>v===null?'—':String(v).replace('.',',')+' %';
/** Change of a conversion in percentage points: «+2,1 п.п.»; null when either week has none. */
export function points(now:number|null,before:number|null){if(now===null||before===null)return null;const d=Math.round((now-before)*10)/10;return (d>0?'+':d<0?'−':'')+String(Math.abs(d)).replace('.',',')+' п.п.';}
const day=(v:string)=>new Date(v+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
/** «8–14 окт.» for a WB funnel period. */
export const span=(p:Period)=>p?day(p.start)+' – '+day(p.end):'';
/** The table as CSV rows. */
export function funnelRows(items:FunnelItem[]){return [['Артикул','Товар','Открыли карточку','Открыли неделей раньше','В корзину, шт.','Конверсия в корзину, %','Заказы, шт.','Конверсия корзины в заказ, %','Заказано на, ₽','Доставка, часов','Рейтинг','Что не так'],
 ...items.map(i=>[i.code,i.name,String(i.now.openCount),String(i.before.openCount),String(i.now.cartCount),i.now.to_cart===null?'':decimal(i.now.to_cart),String(i.now.orderCount),i.now.to_order===null?'':decimal(i.now.to_order),String(i.now.orderSum),i.now.ready_hours?String(i.now.ready_hours):'',i.rating===null?'':decimal(i.rating),[...i.flags.map(f=>FLAG[f].name),...i.causes].join('; ')])];}
/** Which items a filter keeps. */
export function pick(items:FunnelItem[],filter:string){return items.filter(i=>!filter||(filter==='worse'?i.causes.length>0:i.flags.includes(filter as Flag)));}
function Trend({now,before}:{now:number|null;before:number|null}){const p=points(now,before);if(!p)return null;return <span className={'fat-delta'+(p.startsWith('−')?' fat-down':p.startsWith('+')?' fat-up':'')}>{p}</span>;}
/** WB funnel of every card for the last full week: opens, cart, orders, and the cards that lose buyers. */
export function SalesFunnel({fixedProvider}:{fixedProvider?:'wb'|'ozon'}={}){const user=useSession(),path=usePathname();const [filter,setFilter]=useState('');const params=useSearchParams(),router=useRouter();const [selection,setSelection]=useState<'wb'|'ozon'>(params.get('provider')==='ozon'?'ozon':'wb');const provider=fixedProvider??selection;const setProvider=(value:'wb'|'ozon')=>{setSelection(value);const next=new URLSearchParams(params.toString());next.set('provider',value);router.push(path+'?'+next,{scroll:false});};
 const query=useQuery({queryKey:['sales-funnel',provider],queryFn:()=>api<Funnel>('/v2/sales/funnel?provider='+provider)});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<><EntityHeader title={fixedProvider?'Воронка продаж · '+(fixedProvider==='wb'?'WB':'Ozon'):'Воронка продаж'} description="Открытия карточек, корзины и заказы за неделю по выбранной площадке"/>{!fixedProvider&&<Select label="Площадка" value={provider} onChange={event=>setProvider(event.target.value==='ozon'?'ozon':'wb')}><option value="wb">WB</option><option value="ozon">Ozon</option></Select>}<SourceNotices sources={query.data?.sources}/></>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.connected)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Площадка не подключена" description="Подключите кабинет для загрузки просмотров карточек, корзин и заказов." href="/settings/integrations" label="Подключения"/></>;
 if(!d.items.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Воронка ещё не загружена" description="Данные появятся после полной успешной загрузки выбранной площадки." href="/settings/integrations" label="Подключения"/></>;
 const t=d.totals,shown=pick(d.items,filter),flagged=d.items.filter(i=>i.flags.length);
 return <>{header}<Tabs active={path} items={tabs}/>
  {d.period&&<p className="fat-muted">Неделя {span(d.period.now)} в сравнении с {span(d.period.before)}</p>}
  <KpiRow items={[
   {label:'Открыли карточки',help:{id:'sales-funnel.7978666a',context:{value:t.now.openCount,unit:'number'}} as const,value:number(t.now.openCount),note:<><Delta value={change(t.now.openCount,t.before.openCount)}/> к прошлой неделе</>},
   {label:'Положили в корзину',help:{id:'sales-funnel.38ab158a'} as const,value:pct(t.now.to_cart),note:<>{number(t.now.cartCount)} шт. · <Trend now={t.now.to_cart} before={t.before.to_cart}/></>},
   {label:'Заказали из корзины',help:{id:'sales-funnel.bdee4fc2'} as const,value:pct(t.now.to_order),note:<>{number(t.now.orderCount)} заказов · <Trend now={t.now.to_order} before={t.before.to_order}/></>},
   {label:'Заказано на',help:{id:'sales-funnel.8e8e72e8',context:{value:t.now.orderSum,unit:'money',rounding:true}} as const,value:money(t.now.orderSum),note:<><Delta value={change(t.now.orderSum,t.before.orderSum)}/> к прошлой неделе</>},
  ]} help={{id:'sales-funnel.block',context:responseHelpContext(d)}}/>
  {flagged.length>0&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-funnel.8f9f970d'}}>Где теряются покупатели</HelpHeading>
   <p className="fat-muted">Среди карточек, которые открыли хотя бы {d.min_opens} раз, обычно кладут в корзину {pct(d.norm.to_cart)} открывших, а заказывают {pct(d.norm.to_order)} положивших{d.norm.ready_hours?`; заказ доходит до пункта выдачи за ${ready(d.norm.ready_hours)}`:''}. Ниже — карточки заметно хуже этого.</p>
   {(['cart','order','delivery'] as const).map(f=>{const list=flagged.filter(i=>i.flags.includes(f));return list.length>0&&<div key={f}><h3>{FLAG[f].name} · {list.length}</h3><p className="fat-muted">{FLAG[f].why}</p>
    <ul className="fat-list fat-compact">{list.map(i=><li key={i.id}><Link className="fat-link" href={'/products/'+i.id+'/sales'}>{i.name}</Link><small>{f==='cart'?`${pct(i.now.to_cart)} в корзину при ${number(i.now.openCount)} открытиях`:f==='order'?`${pct(i.now.to_order)} из корзины в заказ · в корзине ${number(i.now.cartCount)} шт.${i.flags.includes('delivery')?' · доставка '+ready(i.now.ready_hours):''}`:`доставка ${ready(i.now.ready_hours)} · из корзины в заказ ${pct(i.now.to_order)}`}</small></li>)}</ul></div>;})}
  </section>}
  <section className="fat-panel fat-flush"><div className={`fat-panel-head ${styles.toolbar}`}><HelpHeading as="h2" help={{id:'sales-funnel.a0d17d23'}}>Карточки · {shown.length}</HelpHeading><div className={`fat-row ${styles.controls}`}><div className="fat-chips" role="group" aria-label="Отбор">{FILTERS.map(([k,label])=><button key={k} className="fat-control" aria-pressed={filter===k} onClick={()=>setFilter(k)}>{label}</button>)}</div>
    <Button variant="secondary" onClick={()=>download(`${provider}-funnel-${d.period?.now?.start??''}.csv`,funnelRows(shown))}>Скачать CSV</Button></div></div>
   {shown.length?<div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Воронка по карточкам"><table className="fat-table fat-sales"><thead><tr><th>Товар<ContextHelp help={{id:'sales-funnel.638867d5'}}/></th><th className="fat-num">Открыли<ContextHelp help={{id:'sales-funnel.75df1081'}}/></th><th className="fat-num">В корзину<ContextHelp help={{id:'sales-funnel.f8b39dea'}}/></th><th className="fat-num">Из корзины в заказ<ContextHelp help={{id:'sales-funnel.a709c4ce'}}/></th><th className="fat-num">Заказы<ContextHelp help={{id:'sales-funnel.22ac8458'}}/></th><th className="fat-num">Заказано на<ContextHelp help={{id:'sales-funnel.8e8e72e8'}}/></th><th className="fat-num">Доставка<ContextHelp help={{id:'sales-funnel.dcbcbc1d'}}/></th></tr></thead>
   <tbody><PagedRows items={shown} scope="Funnel" render={i=><tr key={i.id}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+i.id+'/sales'}>{i.name}</Link><small>{i.code}{i.rating!==null?' · рейтинг карточки '+String(i.rating).replace('.',',')+' из 10':''}</small>
     {(i.flags.length>0||i.causes.length>0)&&<div className="fat-row">{i.flags.map(f=><Badge key={f} tone="warning">{FLAG[f].name}</Badge>)}{i.causes.length>0&&<Badge tone="error">Хуже прошлой недели</Badge>}</div>}</div></div></td>
    <td className="fat-num" data-label="Открыли">{number(i.now.openCount)}<br/><Delta value={change(i.now.openCount,i.before.openCount)}/><span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-funnel.75df1081'}}/></span></td>
    <td className="fat-num" data-label="В корзину">{pct(i.now.to_cart)}<br/><Trend now={i.now.to_cart} before={i.before.to_cart}/><span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-funnel.f8b39dea'}}/></span></td>
    <td className="fat-num" data-label="Из корзины в заказ">{pct(i.now.to_order)}<br/><Trend now={i.now.to_order} before={i.before.to_order}/><span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-funnel.a709c4ce'}}/></span></td>
    <td className="fat-num" data-label="Заказы">{number(i.now.orderCount)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-funnel.22ac8458'}}/></span></td><td className="fat-num" data-label="Заказано на">{money(i.now.orderSum)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-funnel.8e8e72e8'}}/></span></td><td className="fat-num" data-label="Доставка">{ready(i.now.ready_hours)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-funnel.dcbcbc1d'}}/></span></td></tr>}/></tbody></table></div>
   :<p className="fat-muted fat-pad">Под этот отбор карточек нет.</p>}</section>
  <p className="fat-muted fat-footnote">Сравниваются две полные недели по данным выбранной площадки: открытия карточки, добавления в корзину и заказы. Срок доставки показывается при наличии у источника. «Хуже прошлой недели» — карточку открыли на 20 % реже или конверсия упала на пятую часть и больше.{d.unlinked>0?` Карточек без связи с товаром: ${d.unlinked} — их здесь нет.`:''}</p>
 </>;}

/** Shared selector keeps each marketplace funnel in its own source units. */
export function FunnelPlatforms(){const params=useSearchParams(),provider=params.get('provider');return provider==='wb'||provider==='ozon'?<SalesFunnel key={provider} fixedProvider={provider}/>:<><SalesFunnel fixedProvider="wb"/><SalesFunnel fixedProvider="ozon"/></>;}
