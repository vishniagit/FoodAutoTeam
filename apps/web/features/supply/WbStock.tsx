'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number,timestamp} from '../../lib/format';
import {Badge,Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,KpiRow} from '../../ui';
import {PagedRows} from '../../ui/PagedRows';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download} from '../../lib/csv';
import {ready} from '../sales/Funnel';
import styles from './WbStock.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
export type WbStatus='stuck'|'ship'|'own'|'ok';
export type WbCard={id:string;code:string;name:string;photo_url:string|null;nm_id:string;article:string|null;unit_factor:number;stock:number;returning:number;to_buyers:number;availability:string|null;availability_label:string|null;
 sold_wb:number;sold_own:number;own_share:number|null;daily:string;daily_wb:string;cover_days:string|null;ship:number;status:WbStatus;price:string|null;value:string|null;ready_hours:number|null};
export type WbStock={connected:boolean;loaded:boolean;updated_at:string|null;until:string;window:number;days:number;choices:number[];stuck_days:number;minimum:number;
 totals:{stock:number;sold_wb:number;sold_own:number;stuck:number;stuck_units:number;stuck_value:string|null;ship:number;ship_units:number};unlinked:number;items:WbCard[]};
export const STATUS:Record<WbStatus,{name:string;tone:string}>={stuck:{name:'Лежит и не продаётся',tone:'error'},ship:{name:'Можно довезти',tone:'warning'},own:{name:'Только со своего склада',tone:'neutral'},ok:{name:'В норме',tone:'success'}};
/** How long the stock in WB warehouses lasts at the rate it sells from them, in words. */
export function cover(c:Pick<WbCard,'stock'|'cover_days'>){if(!c.stock)return 'нет на складах WB';if(c.cover_days===null)return 'со складов WB не продавался';const d=Number(c.cover_days);return d>365?'больше чем на год':'на '+number(d)+' дн.';}
/** The list as CSV rows. */
export function wbRows(items:WbCard[]){return [['Артикул','Товар','Карточка WB','Что с запасом','На складах WB, шт.','Возвращается от покупателей, шт.','Продано со складов WB за 28 дней, шт.','Продано со своего склада за 28 дней, шт.','Хватит запаса на WB','Довезти, шт.','Оценка WB','По цене продажи, ₽'],
 ...items.map(i=>[i.code,i.name,i.nm_id,STATUS[i.status].name,String(i.stock),String(i.returning),String(i.sold_wb),String(i.sold_own),cover(i),String(i.ship),i.availability_label??'',i.value??''])];}
/** Stock in WB warehouses against where WB sales ship from: stock that does not sell and what can be shipped. */
export function WbStockPage({period}:{period?:string}){const user=useSession(),path=usePathname(),router=useRouter();const [status,setStatus]=useState<WbStatus|''>('');
 const days=[14,28,42].includes(Number(period))?Number(period):28;
 const query=useQuery({queryKey:['supply-wb',days],queryFn:()=>api<WbStock>('/v2/supply/wb?days='+days)});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const header=<EntityHeader title="Запас на складах WB" description="Сколько товара лежит на складах Wildberries, продаётся ли он оттуда и что можно довезти"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,t=d.totals;
 if(!d.connected)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Wildberries не подключён" description="Подключите кабинет WB, и здесь появится запас на его складах и продажи с них." href="/settings/integrations" label="Подключения"/></>;
 if(!d.items.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Данных пока нет" description="Остатки и продажи WB ещё не загружены или товары не связаны с карточками." href="/settings/integrations" label="Подключения"/></>;
 const sold=t.sold_wb+t.sold_own,shown=d.items.filter(i=>!status||i.status===status),present=(['stuck','ship','own','ok'] as const).filter(s=>d.items.some(i=>i.status===s));
 return <>{header}<Tabs active={path} items={tabs}/>
  <KpiRow items={[
   {label:'На складах WB',help:{id:'supply-wb-stock.e5078da4'} as const,value:number(t.stock)+' шт.',note:`по ${d.items.filter(i=>i.stock).length} карточкам`},
   {label:'Продано со складов WB',help:{id:'supply-wb-stock.71df79c3'} as const,value:`${sold?Math.round(t.sold_wb*100/sold):0} %`,note:`${number(t.sold_wb)} из ${number(sold)} шт. за ${d.window} дней, остальное — со своего склада`},
   {label:'Лежит и не продаётся',help:{id:'supply-wb-stock.fd7009db'} as const,value:number(t.stuck_units)+' шт.',note:`${number(t.stuck)} карточек${t.stuck_value&&Number(t.stuck_value)?' · ≈ '+money(t.stuck_value):''}`},
   {label:'Можно довезти',help:{id:'supply-wb-stock.7b05e239'} as const,value:number(t.ship_units)+' шт.',note:`${number(t.ship)} карточек, запас на ${d.days} дней`},
  ]} help={{id:'supply-wb-stock.block',context:responseHelpContext(d)}}/>
  {t.stuck>0&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'supply-wb-stock.7b2e15f0'}}>Сначала — запас, который не продаётся</HelpHeading>
   <p>У {number(t.stuck)} карточек товар лежит на складах WB, но почти не продаётся оттуда: его хватило бы больше чем на {d.stuck_days} дней, а покупатели получают его со своего склада. Пока причина не ясна, довозить на WB рискованно — новый товар может лечь туда же.</p>
   <p className="fat-muted">По сайту не видно, на каком складе WB лежит товар: базовый ключ WB этого не отдаёт. Проверьте в кабинете WB (Остатки → по складам), где он и доступен ли к продаже — например, не ждёт ли маркировки, не в карантине ли, не лежит ли на складе далеко от покупателей. Оценка WB для большинства таких карточек — «неликвид».</p></section>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'supply-wb-stock.a0d17d23'}}>Карточки · {shown.length}</HelpHeading><div className="fat-row">
    <div className="fat-chips" role="group" aria-label="Что с запасом"><button className="fat-control" aria-pressed={!status} onClick={()=>setStatus('')}>Все</button>{present.map(s=><button key={s} className="fat-control" aria-pressed={status===s} onClick={()=>setStatus(s)}>{STATUS[s].name} · {d.items.filter(i=>i.status===s).length}</button>)}</div>
    <div className="fat-chips" role="group" aria-label="Запас на">{d.choices.map(n=><button key={n} className="fat-control" aria-pressed={n===d.days} onClick={()=>router.replace(path+'?days='+n)}>{n} дней</button>)}</div>
    <Button variant="secondary" onClick={()=>download(`wb-stock-${d.until}.csv`,wbRows(shown))}>Скачать CSV</Button></div></div>
   {shown.length?<div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Запас на складах WB по карточкам"><table className="fat-table fat-sales"><thead><tr><th>Товар<ContextHelp help={{id:'supply-wb-stock.638867d5'}}/></th><th>Что с запасом<ContextHelp help={{id:'supply-wb-stock.1037d3f4'}}/></th><th className="fat-num">На складах WB<ContextHelp help={{id:'supply-wb-stock.e5078da4'}}/></th><th className="fat-num">Продано за {d.window} дней<ContextHelp help={{id:'supply-wb-stock.5f1770bd'}}/></th><th className="fat-num">Хватит<ContextHelp help={{id:'supply-wb-stock.5cb43d6b'}}/></th><th className="fat-num">Довезти<ContextHelp help={{id:'supply-wb-stock.938f2f9d'}}/></th><th className="fat-num">Доставка<ContextHelp help={{id:'supply-wb-stock.dcbcbc1d'}}/></th>{t.stuck_value!==null&&<th className="fat-num">По цене продажи<ContextHelp help={{id:'supply-wb-stock.7ba78d68'}}/></th>}</tr></thead>
   <tbody><PagedRows items={shown} scope="WbStock" render={i=><tr key={i.nm_id}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+i.id+'/stock'}>{i.name}</Link><small>{i.code} · WB {i.nm_id}{i.unit_factor>1?` · в карточке ${i.unit_factor} шт.`:''}</small></div></div></td>
    <td className={styles.status} data-label="Что с запасом"><Badge tone={STATUS[i.status].tone}>{STATUS[i.status].name}</Badge>{i.availability_label&&<><br/><small className="fat-muted">оценка WB: {i.availability_label}</small></>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'supply-wb-stock.1037d3f4'}}/></span></td>
    <td className="fat-num" data-label="На складах WB">{number(i.stock)}{i.returning?<><br/><small className="fat-muted">+{number(i.returning)} возвращается</small></>:null}<span className="fat-mobile-column-help"><ContextHelp help={{id:'supply-wb-stock.e5078da4'}}/></span></td>
    <td data-label="Продано">{number(i.sold_wb)} со складов WB<br/><small className="fat-muted">{number(i.sold_own)} со своего</small></td>
    <td data-label="Хватит">{cover(i)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'supply-wb-stock.5cb43d6b'}}/></span></td>
    <td className="fat-num" data-label="Довезти">{i.ship?<strong>{number(i.ship)} шт.</strong>:<span className="fat-muted">—</span>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'supply-wb-stock.938f2f9d'}}/></span></td>
    <td className="fat-num" data-label="Доставка">{ready(i.ready_hours)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'supply-wb-stock.dcbcbc1d'}}/></span></td>
    {t.stuck_value!==null&&<td className="fat-num" data-label="По цене продажи">{i.value?money(i.value):<span className="fat-muted">—</span>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'supply-wb-stock.7ba78d68'}}/></span></td>}</tr>}/></tbody></table></div>
   :<EmptyState title="Карточек по фильтру нет" description="Выберите другой статус запаса или вернитесь ко всем карточкам." action={<Button variant="secondary" onClick={()=>setStatus('')}>Все карточки WB</Button>}/>}</section>
  <p className="fat-muted fat-footnote">Остатки WB на {timestamp(d.updated_at)} — одним числом по всем складам WB, как их отдаёт базовый ключ. Продажи — за {d.window} полных дней по {d.until}, по типу склада в отчёте WB. «Лежит и не продаётся» — на складах WB от 20 шт., со своего склада продажи есть, а продаж со складов WB хватило бы больше чем на {d.stuck_days} дней или их не было. «Довезти» — сколько нужно на {d.days} дней всех продаж WB этой карточки за вычетом того, что уже на складах WB и возвращается от покупателей; меньше {d.minimum} шт. не предлагается. Количество — в штуках карточки WB. Доставка — срок до пункта выдачи по оценке WB за прошлую неделю. Сайт ничего не отправляет в WB: поставку создают в кабинете WB.{d.unlinked?` Карточек WB без связи с товаром: ${d.unlinked}.`:''}</p>
 </>;}
/** The product's WB warehouse stock and where its WB sales ship from, for its stock tab; nothing without WB data. */
export function ProductWb({id}:{id:string}){const query=useQuery({queryKey:['supply-wb',28],queryFn:()=>api<WbStock>('/v2/supply/wb?days=28')});
 const cards=query.data?.items.filter(i=>i.id===id)??[];
 if(!cards.length)return null;
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'supply-wb-stock.038c4015'}}>Склады WB и продажи с них</HelpHeading>
  {cards.map(c=><p key={c.nm_id}><Badge tone={STATUS[c.status].tone}>{STATUS[c.status].name}</Badge> На складах WB {number(c.stock)} шт. ({cover(c)}). За {query.data!.window} дней со складов WB продано {number(c.sold_wb)} шт., со своего склада — {number(c.sold_own)} шт.{c.ship?` Можно довезти ${number(c.ship)} шт. на ${query.data!.days} дней.`:''}{c.status==='stuck'?' Проверьте в кабинете WB, на каком складе лежит товар и доступен ли он к продаже.':''}</p>)}
  <p className="fat-muted"><Link className="fat-link" href="/supply/wb">Весь запас на складах WB</Link></p></section>;}
