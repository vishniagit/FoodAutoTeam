'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
type Option={price:number;change:number;payout_change:number|null;weekly?:number|null;current_price?:string;units?:number};
type Item={id:string;code:string;name:string;photo_url:string|null;units:number;current_price:string;payout_share:number|null;price_index:string;price_index_label:string;index_value:number;external_price:string;external_source:'own'|'other';buyer_price:string;ozon:Option|null;wb:Option|null;profit_now?:string|null;profit_after?:string|null};
type Data={since:string;until:string;items:Item[];own_source:number;loaded:boolean};
const TONE:Record<string,string>={SUPER:'success',GREEN:'success',YELLOW:'warning',RED:'error'};
const signed=(v:number)=>(v>0?'+':v<0?'−':'')+number(Math.abs(v));
export function PriceIndex(){const user=useSession(),path=usePathname();const [all,setAll]=useState(false);
 const query=useQuery({queryKey:['price-index'],queryFn:()=>api<Data>('/v2/sales/prices/index')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Индекс цен Ozon" description="Ozon сравнивает цену для покупателя с самой низкой ценой этого товара на других площадках и реже показывает товары, которые дороже"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const data=query.data;
 if(!data.loaded)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Цены ещё не загружены" description="Индекс приходит вместе с ценами Ozon — поток «цены» в подключениях." href="/settings/integrations" label="Подключения"/></>;
 const bad=data.items.filter(i=>i.price_index==='RED'||i.price_index==='YELLOW');const rows=all?data.items:bad;
 const count=(c:string)=>data.items.filter(i=>i.price_index===c).length;
 const ozonWeekly=bad.reduce((s,i)=>s+(i.ozon?.weekly??0),0);
 const wbWeekly=bad.reduce((s,i)=>s+(i.wb&&i.wb.payout_change!==null?i.wb.payout_change*(i.wb.units??0):0),0);
 return <>{header}<Tabs active={path} items={tabs}/>
 {data.own_source>0&&<p className="fat-notice">Ozon сравнивает {data.own_source===data.items.length?`все ${data.items.length}`:`${data.own_source} из ${data.items.length}`} товаров с <strong>вашей же ценой на другой площадке</strong> (WB): там покупатель платит меньше — в основном из-за скидки самой площадки WB. Выровнять можно двумя способами: снизить цену на Ozon или поднять цену на WB.</p>}
 <div className="fat-kpis">
  <article className="fat-kpi fat-kpi-alert"><span>Невыгодная цена</span><strong>{count('RED')}</strong><small>Ozon заметно понижает показы</small></article>
  <article className="fat-kpi"><span>Умеренная цена</span><strong>{count('YELLOW')}</strong><small>{count('GREEN')+count('SUPER')} товаров с выгодной ценой</small></article>
  <article className="fat-kpi"><span>Снизить на Ozon</span><strong>{signed(ozonWeekly)} ₽</strong><small>в неделю к выплатам Ozon при текущих продажах</small></article>
  <article className="fat-kpi"><span>Поднять на WB</span><strong>{signed(wbWeekly)} ₽</strong><small>в неделю к выплатам WB, если продажи WB не упадут</small></article>
 </div>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>{all?'Все товары с индексом':'Невыгодная и умеренная цена'} · {rows.length}</h2><div className="fat-segmented" role="group" aria-label="Показать"><button aria-pressed={!all} onClick={()=>setAll(false)}>Требуют решения</button><button aria-pressed={all} onClick={()=>setAll(true)}>Все</button></div></div>
  {rows.length?<div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales fat-prices"><thead><tr><th>Товар</th><th className="fat-num">Продано на Ozon за неделю</th><th className="fat-num">Покупатель платит</th><th className="fat-num">Вариант 1: цена Ozon</th><th className="fat-num">Вариант 2: цена WB</th></tr></thead>
  <tbody>{rows.map(i=><tr key={i.id}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link href={'/products/'+i.id+'/economics'}>{i.name}</Link><small><Badge tone={TONE[i.price_index]??'neutral'}>{i.price_index_label}</Badge> индекс {i.index_value.toFixed(2).replace('.',',')}</small></div></div></td>
   <td className="fat-num" data-label="Продано за неделю">{number(i.units)}</td>
   <td className="fat-num" data-label="Покупатель платит">Ozon {money(i.buyer_price)}<small>{i.external_source==='own'?'ваш WB':'другая площадка'} {money(i.external_price)}</small></td>
   <td className="fat-num" data-label="Вариант 1: Ozon">{i.ozon?<><strong>{money(i.current_price)} → {money(i.ozon.price)}</strong>{i.ozon.payout_change!==null&&<small>{signed(i.ozon.payout_change)} ₽ с шт. · {signed(i.ozon.weekly??0)} ₽ в неделю</small>}{i.profit_after&&<small>прибыль с шт.: {money(i.profit_now)} → {money(i.profit_after)}</small>}</>:<span className="fat-muted">не нужно</span>}</td>
   <td className="fat-num" data-label="Вариант 2: WB">{i.wb?<><strong>{money(i.wb.current_price)} → {money(i.wb.price)}</strong>{i.wb.payout_change!==null&&<small>{signed(i.wb.payout_change)} ₽ с шт. · продано на WB {number(i.wb.units??0)} шт./нед.</small>}</>:<span className="fat-muted">{i.ozon?'нет продаж на WB':'не нужно'}</span>}</td></tr>)}</tbody></table></div>
  :<EmptyState title="Все цены выгодные" description="Товаров с невыгодной и умеренной ценой на Ozon нет."/>}
 </section>
 <p className="fat-muted fat-footnote">Индекс — отношение цены для покупателя на Ozon к самой низкой цене этого товара на других площадках; данные Ozon, обновляются вместе с ценами. Вариант 1 — цена продавца на Ozon, при которой покупатель на Ozon платит не больше, чем на другой площадке; вариант 2 — цена продавца на WB, при которой покупатель на WB платит столько же, сколько на Ozon. Изменение выплат считается по текущей доле выплаты площадки за 4 недели ({data.since} — {data.until} для «за неделю»); скидки площадок — проценты, поэтому цена для покупателя меняется пропорционально. Цены сайт не меняет — изменение делается в кабинете площадки или через <Link href="/sales/prices/preview">предпросмотр изменения цены</Link>.</p>
 </>;}
