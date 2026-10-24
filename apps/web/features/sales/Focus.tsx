'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number,percent} from '../../lib/format';
import {EntityHeader,Tabs,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {stockNote,type Item} from './Abc';
import {signed,unseen,type Effect} from './PriceEffect';
import {FLAG,type Funnel} from './Funnel';
import {type Month} from './Month';
import {kindsNote,type Stuck} from '../supply/Stuck';
import {type WbStock} from '../supply/WbStock';
import {lasts,part,type Turnover} from '../supply/Turnover';
import {dearer,schemeNote,type OzonFees} from '../finance/OzonFees';
import {signed as trendSigned,trendNote,type Trends} from './Trends';
import {MAIN as LAGGING,channelNote,type Channels} from './Channels';
export type Line={id:string|null;name:string;note:string};
export type Card={key:string;title:string;value:string;note:string;tone:'bad'|'ok'|'info';lines:Line[];href:string;link:string};
const plural=(n:number,one:string,few:string,many:string)=>{const t=n%10,h=n%100;return t===1&&h!==11?one:t>=2&&t<=4&&(h<12||h>14)?few:many;};
/** The week's main points from each report, as cards; a report that is not loaded or not allowed gives no card. */
export function digest({month,abc,effect,funnel,wb,stuck,turnover,fees,trends,channels}:{month?:Month;abc?:{items:Item[]};effect?:Effect;funnel?:Funnel;wb?:WbStock;stuck?:Stuck;turnover?:Turnover;fees?:OzonFees;trends?:Trends;channels?:Channels}):Card[]{const out:Card[]=[];
 if(month&&(Number(month.total.so_far)||Number(month.total.previous_month))){const t=month.total,low=(t.vs_previous_month??0)<0;
  out.push({key:'month',title:'Прогноз месяца',value:money(t.forecast),note:`${signed(t.vs_previous_month)} к прошлому месяцу · с начала месяца ${money(t.so_far)}`,tone:low?'bad':'ok',
   lines:month.down.slice(0,3).map(m=>({id:m.id,name:m.name,note:`${money(m.change).replace('-','−')} к тем же дням`})),href:'/sales/month',link:'Прогноз месяца'});}
 if(abc){const short=abc.items.filter(i=>i.grade==='A'&&i.stock.length);
  out.push({key:'leaders',title:'Лидеры с малым запасом',value:number(short.length),note:short.length?'товары группы A, которых нет на складах площадки или хватит меньше чем на 14 дней':'у всех лидеров продаж запаса больше чем на 2 недели',tone:short.length?'bad':'ok',
   lines:short.slice(0,3).map(i=>({id:i.id,name:i.name,note:stockNote(i.stock)})),href:'/sales/abc',link:'ABC-анализ'});}
 if(effect){const worse=effect.items.filter(m=>m.verdict==='worse'&&m.price_change>0&&!unseen(m));
  out.push({key:'price',title:'Подорожания хуже площадки',value:number(worse.length),note:`из ${effect.items.filter(m=>m.price_change>0).length} подорожаний за ${effect.weeks} недель покупатели заметили их и выручка отстала от площадки`,tone:worse.length?'bad':'ok',
   lines:worse.slice(0,3).map(m=>({id:m.id,name:m.name,note:`${m.channel}: цена ${signed(m.price_change)}, выручка ${signed(m.revenue_change)} при ${signed(m.market_change)} у площадки`})),href:'/sales/price-effect',link:'Цена и продажи'});}
 if(funnel&&funnel.items.length){const lost=funnel.items.filter(i=>i.flags.length);
  out.push({key:'funnel',title:'Карточки WB теряют покупателей',value:number(lost.length),note:'реже обычного кладут в корзину, заказывают из корзины или долго везут',tone:lost.length?'bad':'ok',
   lines:lost.slice(0,3).map(i=>({id:i.id,name:i.name,note:i.flags.map(f=>FLAG[f].name.toLowerCase()).join(', ')})),href:'/sales/funnel',link:'Воронка WB'});}
 if(wb&&wb.items.length){const t=wb.totals;
  out.push({key:'wb',title:'Запас на складах WB не продаётся',value:number(t.stuck_units)+' шт.',note:`${number(t.stuck)} ${plural(t.stuck,'карточка','карточки','карточек')}${t.stuck_value&&Number(t.stuck_value)?' · ≈ '+money(t.stuck_value):''}; продажи идут со своего склада`,tone:t.stuck?'bad':'ok',
   lines:wb.items.filter(i=>i.status==='stuck').slice(0,3).map(i=>({id:i.id,name:i.name,note:`${number(i.stock)} шт. на WB, продано оттуда ${number(i.sold_wb)} за ${wb.window} дней`})),href:'/supply/wb',link:'Запас на складах WB'});}
 if(stuck&&stuck.loaded){const n=stuck.items.length;
  out.push({key:'stuck',title:'Проблемный запас Ozon',value:number(stuck.units)+' шт.',note:n?`${number(n)} ${plural(n,'товар','товара','товаров')}: истекает срок, ждёт вывоза, брак или не продаётся`:'весь запас на складах Ozon доступен к продаже',tone:n?'bad':'ok',
   lines:stuck.items.slice(0,3).map(i=>({id:i.id,name:i.name,note:kindsNote(i.kinds)})),href:'/supply/stuck',link:'Проблемный запас Ozon'});}
 if(turnover&&turnover.items.length&&turnover.value!==null){const slow=turnover.bands.filter(b=>b.band==='slow'||b.band==='stuck'),value=slow.reduce((s,b)=>s+Number(b.value),0);
  out.push({key:'turnover',title:'Деньги в медленном запасе',value:money(String(value)),note:`${part(value,turnover.value)} запаса на складах площадок по цене продажи хватит больше чем на 60 дней или он не продаётся`,tone:value>Number(turnover.value)/3?'bad':'ok',
   lines:turnover.items.filter(i=>i.band==='slow'||i.band==='stuck').slice(0,3).map(i=>({id:i.id,name:i.name,note:`${i.provider==='wb'?'WB':i.provider==='ym'?'Яндекс Маркет':'Ozon'}: ${number(i.available)} шт., ${lasts(i)}`})),href:'/supply/turnover',link:'Оборачиваемость запаса'});}
 if(fees&&fees.connected&&Number(fees.total.revenue)&&fees.total.payout_pct!==null){const t=fees.total,up=(fees.trend?.change??0)>=0.5;
  out.push({key:'ozon-fees',title:'Удержания Ozon',value:percent(Math.round((100-(t.payout_pct??100))*10)/10),note:`выручки за ${fees.days} дней: комиссия ${percent(t.commission_pct)}, логистика ${percent(t.logistics_pct)}${up&&fees.trend?` · комиссия выросла на ${number(fees.trend.change)}\u00a0п.\u00a0п.`:''}${Number(fees.fbs.extra)>0?` · со своего склада дороже на ${money(fees.fbs.extra)}`:''}`,tone:up?'bad':'info',
   lines:dearer(fees.items).slice(0,3).map(i=>({id:i.id,name:i.name,note:`логистика ${schemeNote(i)} за шт.`})),href:'/finance/ozon-fees',link:'Удержания Ozon'});}
 if(trends&&trends.items.length){const n=(k:string)=>trends.statuses.find(x=>x.key===k)?.count??0,stopped=n('stopped'),pick=[...trends.items.filter(i=>i.status==='stopped'),...trends.items.filter(i=>i.short),...trends.items.filter(i=>i.status==='down')];
  out.push({key:'trends',title:'Динамика продаж',value:`${number(n('up'))} ↑ · ${number(n('down')+stopped)} ↓`,note:`растут и падают на ${trends.step} % и больше за 4 недели к 4 предыдущим${stopped?` · перестали продаваться — ${number(stopped)}`:''}${trends.short?` · растут быстрее запаса — ${number(trends.short)}`:''}`,tone:stopped||trends.short?'bad':'info',
   lines:pick.slice(0,3).map(i=>({id:i.id,name:i.name,note:(i.status==='stopped'?'перестал продаваться':trendSigned(i.change))+(trendNote(i,trends.short_days)?' · '+trendNote(i,trends.short_days).replace(/^./,c=>c.toLowerCase()):'')})),href:'/sales/trends',link:'Динамика продаж'});}
 if(channels&&channels.connected){const n=(k:string)=>channels.statuses.find(x=>x.key===k)?.count??0,lag=channels.items.filter(i=>LAGGING.includes(i.status));
  if(lag.length)out.push({key:'channels',title:'WB и Ozon',value:`${number(lag.length)} ${plural(lag.length,'товар','товара','товаров')}`,note:`на одной площадке продаются заметно хуже, чем на другой · разрыв ${money(channels.gap_revenue)} за ${channels.weeks} недели${n('no_card')?` · без карточки на второй площадке — ${number(n('no_card'))}`:''}`,tone:n('no_card')||n('no_stock')?'bad':'info',
   lines:lag.slice(0,3).map(i=>({id:i.id,name:i.name,note:channelNote(i).replace(/^./,c=>c.toLowerCase())})),href:'/sales/channels',link:'WB и Ozon'});}
 return out;}
/** One page with the main points of the week across sales and stock reports. */
export function SalesFocus(){const user=useSession(),path=usePathname(),can=(p:string)=>user.permissions.includes(p);
 const month=useQuery({queryKey:['sales-month'],queryFn:()=>api<Month>('/v2/sales/month'),enabled:can('marketplace_reports.read')});
 const abc=useQuery({queryKey:['sales-abc',90],queryFn:()=>api<{items:Item[]}>('/v2/sales/abc?days=90'),enabled:can('marketplace_reports.read')});
 const effect=useQuery({queryKey:['price-effect',''],queryFn:()=>api<Effect>('/v2/sales/price-effect'),enabled:can('sales.read')});
 const funnel=useQuery({queryKey:['sales-funnel'],queryFn:()=>api<Funnel>('/v2/sales/funnel'),enabled:can('sales.read')});
 const wb=useQuery({queryKey:['supply-wb',28],queryFn:()=>api<WbStock>('/v2/supply/wb?days=28'),enabled:can('catalog.read')});
 const stuck=useQuery({queryKey:['supply-stuck'],queryFn:()=>api<Stuck>('/v2/supply/stuck'),enabled:can('catalog.read')});
 const turnover=useQuery({queryKey:['supply-turnover'],queryFn:()=>api<Turnover>('/v2/supply/turnover'),enabled:can('catalog.read')});
 const fees=useQuery({queryKey:['finance-ozon-fees'],queryFn:()=>api<OzonFees>('/v2/finance/ozon-fees'),enabled:can('finance.read')});
 const trends=useQuery({queryKey:['sales-trends'],queryFn:()=>api<Trends>('/v2/sales/trends'),enabled:can('sales.read')});
 const channels=useQuery({queryKey:['sales-channels'],queryFn:()=>api<Channels>('/v2/sales/channels'),enabled:can('sales.read')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const all=[month,abc,effect,funnel,wb,stuck,turnover,fees,trends,channels],loading=all.some(q=>q.isPending&&q.fetchStatus!=='idle'),failed=all.filter(q=>q.error).length;
 const cards=digest({month:month.data,abc:abc.data,effect:effect.data,funnel:funnel.data,wb:wb.data,stuck:stuck.data,turnover:turnover.data,fees:fees.data,trends:trends.data,channels:channels.data});
 return <><EntityHeader title="Главное за неделю" description="Что требует внимания в продажах и запасе — коротко, со ссылками на подробные экраны"/><Tabs active={path} items={tabs}/>
  {failed>0&&<p className="fat-notice">Часть отчётов не загрузилась ({failed}). Остальное — ниже; обновите страницу позже.</p>}
  <div className="fat-grid">{cards.map(c=><section key={c.key} className="fat-panel"><h2>{c.title}</h2><p><strong className={c.tone==='bad'?'fat-negative':undefined} style={{fontSize:'24px'}}>{c.value}</strong></p><p className="fat-muted">{c.note}</p>
   {c.lines.length>0&&<ul className="fat-list fat-compact">{c.lines.map((l,i)=><li key={(l.id??'')+i}>{l.id?<Link className="fat-link" href={'/products/'+l.id}>{l.name}</Link>:<span>{l.name}</span>}<small>{l.note}</small></li>)}</ul>}
   <p><Link className="fat-link" href={c.href}>{c.link} →</Link></p></section>)}</div>
  {loading&&<Skeleton/>}
  {!loading&&!cards.length&&<p className="fat-muted">Отчётов, доступных вашей роли, пока нет или данные ещё не загружены.</p>}
  <p className="fat-muted fat-footnote">Собрано из экранов «Прогноз месяца», «ABC-анализ», «Цена и продажи», «Воронка WB», «Запас на складах WB», «Проблемный запас Ozon», «Оборачиваемость запаса», «Удержания Ozon», «Динамика продаж» и «WB и Ozon» — каждая карточка ведёт на свой экран. Показаны только отчёты, доступные вашей роли.</p>
 </>;}
