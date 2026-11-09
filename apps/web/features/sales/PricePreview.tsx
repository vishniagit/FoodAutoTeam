'use client';
import {ListCount} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useMemo,useRef,useState} from 'react';
import Link from 'next/link';
import styles from '../../ui/OverviewTiles.module.css';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery,useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useFormGuard} from '../../ui/FormGuard';
import {SearchInput} from '../../ui/SearchInput';
import {money,number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,Button,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {ContextHelp,HelpHeading,HelpField} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Index={value:number;color:string|null;label:string|null;external_price:string|null;external_source:string|null;wb_price:string|null};
export type Channel={provider:string;offer_id?:string;name:string;current_price:string|null;seller_price:string|null;buyer_price:string|null;payout:string|null;units_week:number;realised:string;keep:string|null;fixed:string|null;buyer_ratio:string|null;commission_percent:number|null;actions:string[];cost?:string|null;index?:Index;complete?:boolean;includes_logistics?:boolean;missing_actions?:{label:string;href:string}[]};
type Preview={id:string;name:string;code:string;photo_url:string|null;channels:Channel[];history:{since:string;until:string;channels:Record<string,{units:number;price:string}>}[];finance:boolean};
type PriceRow={id:string;code:string;name:string;photo_url:string|null;provider:string;units:number;current_price:string|null};
const NAMES:Record<string,string>={wb:'WB',ozon:'Ozon',ym:'Яндекс Маркет'};
const signed=(v:number,f:(x:number)=>string=money)=>(v>0?'+':v<0?'−':'')+f(Math.abs(v));
const day=(v:string)=>new Date(v+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
/** Payout and profit per unit for a price, from the coefficients of the server. */
export function calc(c:Channel,price:number){const seller=price*Number(c.realised);const payout=c.keep==null||c.fixed==null?null:seller*Number(c.keep)-Number(c.fixed);
 return {seller,payout,buyer:c.buyer_ratio?seller*Number(c.buyer_ratio):null,profit:c.cost!=null&&payout!==null?payout-Number(c.cost):null};}
export function priceIndex(c:Channel,price:number,wb?:Channel,wbPrice?:number){
 if(!c.index||c.current_price===null||Number(c.current_price)<=0)return null;
 let value=c.index.value*price/Number(c.current_price);
 if(c.index.external_source==='own'&&c.index.wb_price!==null&&wb?.current_price!=null&&Number(wb.current_price)>0&&wbPrice!=null&&wbPrice>0)value=value*Number(wb.current_price)/wbPrice;
 return Number.isFinite(value)?value:null;
}
type Pick=PriceRow&{channels:string[];total:number};
/** Products by units sold over the week, most first. */
const pickColumns:ColumnDef<Pick>[]=[
 {id:'name',header:'Товар',accessorFn:p=>p.name+' '+p.code,meta:{help:{id:'sales-price-preview.638867d5'}},cell:({row:{original:p}})=><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/sales/prices/preview?sku='+encodeURIComponent(p.id)}>{p.name}</Link><small>{p.code}</small></div></div>},
 {id:'channels',header:'Площадки',enableSorting:false,meta:{help:{id:'sales-price-preview.c7397f0b'}},cell:({row:{original:p}})=>[...p.channels].sort().reverse().map(c=><Badge key={c} tone={c}>{NAMES[c]??c}</Badge>)},
 {id:'total',header:'Продано за неделю',accessorKey:'total',meta:{numeric:true,help:{id:'sales-price-preview.b62b971d'}},cell:({row:{original:p}})=>number(p.total)},
];
type Week=Preview['history'][number];
function weekColumns(channels:Channel[]):ColumnDef<Week>[]{return [
 {id:'week',header:'Неделя',meta:{help:{id:'sales-price-preview.9207563d'}},cell:({row:{original:w}})=><>{day(w.since)} – {day(w.until)}</>},
 ...channels.map((c):ColumnDef<Week>=>({id:c.provider,header:c.name+': цена · шт.',meta:{numeric:true,help:{id:'sales-price-preview.5482af08'}},cell:({row:{original:w}})=>{const x=w.channels[c.provider];return x?<>{money(x.price)} · <strong>{number(x.units)}</strong></>:<span className="fat-muted">—</span>;}})),
];}
function Picker(){const [q,setQ]=useState('');const query=useQuery({queryKey:['sales-prices'],queryFn:()=>api<{items:PriceRow[]}>('/v2/sales/prices')});
 if(query.isPending)return <Skeleton/>;if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const products=new Map<string,Pick>();
 for(const p of query.data.items){const x=products.get(p.id)??{...p,channels:[],total:0};x.channels.push(p.provider);x.total+=p.units;products.set(p.id,x);}
 const rows=[...products.values()].filter(p=>textMatches(q,p.name,p.code)).sort((a,b)=>b.total-a.total);
 return <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-price-preview.bcfdb554'}}>Выберите товар</HelpHeading><SearchInput label="Поиск товара" placeholder="Название или артикул" value={q} onValueChange={setQ}/></div>
  <ListCount shown={rows.length} total={products.size}/>
  {rows.length?<DataTable data={rows} columns={pickColumns} label="Предпросмотр цены" stickyColumn="name" cards="sales" rowId={p=>p.id}/>:<EmptyState title={q?'Товар не найден':'Нет товаров для расчёта'} description={q?'Попробуйте другое название или артикул.':'Расчёт появится после загрузки продаж и цен площадок.'} action={q?<Button variant="secondary" onClick={()=>setQ('')}>Сбросить поиск</Button>:undefined} href={q?undefined:'/settings/integrations'} label="Подключения"/>}</section>;}
function ChannelCard({c,price,setPrice,index,disabled=false}:{c:Channel;price:number;setPrice:(v:number)=>void;index:number|null;disabled?:boolean}){
 if(c.complete===false)return <section className="fat-panel fat-price-card"><h2>{c.name}</h2><p>{c.current_price===null?'Текущая цена не загружена.':<>Цена продавца: {money(c.current_price)}.</>} Прибыль пока неизвестна.</p>{c.missing_actions?.map(a=><p key={a.label}><Link href={a.href}>{a.label}</Link></p>)}<Link href="/finance/unit">Открыть экономику предложения</Link></section>;
 const now=calc(c,Number(c.current_price)),after=calc(c,price||0);const units=c.units_week;
 if(now.payout===null||after.payout===null)return <section className="fat-panel fat-price-card"><h2>{c.name}</h2><p>Нет полного финансового основания для расчёта.</p><Link href="/finance/unit">Проверить экономику предложения</Link></section>;
 const base=after.profit!==null&&now.profit!==null?'profit':'payout';const unitNow=base==='profit'?now.profit!:now.payout,unitAfter=base==='profit'?after.profit!:after.payout;
 const weekly=(unitAfter-unitNow)*units;const changed=price>0&&price!==Number(c.current_price);
 // Sales per week that keep the same total payout (or profit) at the new price.
 const needed=unitAfter>0?Math.ceil(unitNow*units/unitAfter):null;
 return <section className="fat-panel fat-price-card"><div className="fat-panel-head"><h2><Badge tone={c.provider}>{c.name}</Badge></h2><small className="fat-muted">продаётся ≈{number(units)} шт. в неделю</small></div>
  <HelpField help={{id:'sales.new-price'}} className="fat-price-input">Новая цена продавца, ₽<input type="number" min={1} max={1000000} disabled={disabled} value={Number.isFinite(price)?price||'':''} onChange={e=>setPrice(Math.round(Number(e.target.value)))}/><small>сейчас {money(c.current_price)}{changed&&<> · {signed((price-Number(c.current_price))*100/Number(c.current_price),v=>number(v)+' %')}</>}</small></HelpField>
  <dl className="fat-price-facts">
   {after.buyer!==null&&<><dt>Платит покупатель<ContextHelp help={{id:'sales-price-preview.2dc6fbed'}}/></dt><dd>{money(now.buyer)}{changed&&<> → <strong>{money(after.buyer)}</strong></>}<small>с учётом скидки площадки</small></dd></>}
   <dt>Получаем с 1 шт.<ContextHelp help={{id:'sales-price-preview.e8f4049e'}}/></dt><dd>{money(now.payout)}{changed&&<> → <strong>{money(after.payout)}</strong></>}<small>{c.includes_logistics?'после логистики и остальных учтённых расходов площадки':c.provider==='ozon'?`после комиссии ${c.commission_percent??''} % и доставки`:'после комиссии, без логистики WB'}</small></dd>
   {now.profit!==null&&<><dt>Прибыль с 1 шт.<ContextHelp help={{id:'sales-price-preview.8b437ed3'}}/></dt><dd>{money(now.profit)}{changed&&<> → <strong className={after.profit!<0?'fat-negative':''}>{money(after.profit)}</strong></>}<small>себестоимость {money(c.cost)}</small></dd></>}
   {changed&&<><dt>{base==='profit'?'Прибыль':'Получаем'} за неделю при тех же продажах<ContextHelp help={{id:'sales-price-preview.aeca4670'}}/></dt><dd><strong className={weekly<0?'fat-negative':''}>{signed(weekly)}</strong></dd>
    <dt>{price<Number(c.current_price)?'Чтобы не потерять, продавать':'Можно продавать меньше, до'}<ContextHelp help={{id:'sales.needed-units',context:{value:needed,unit:'number',source:base==='profit'?'База: прибыль единицы':'База: выплата единицы',calculation:needed===null?undefined:helpMoney(unitNow)+' × '+units+' / '+helpMoney(unitAfter)+' → '+needed+' шт./нед. (округление вверх)'}}}/></dt><dd>{needed===null?<span className="fat-negative">убыток с каждой продажи</span>:<><strong>{number(needed)} шт./нед.</strong><small>сейчас {number(units)} · {signed((needed-units)*100/Math.max(units,1),v=>number(Math.round(v))+' %')}</small></>}</dd></>}
   {c.index&&<><dt>Индекс цены Ozon<ContextHelp help={{id:'sales-price-preview.07e8876d',context:{value:c.index.value,unit:'number',provider:'Ozon',source:c.index.external_source==='own'?'Собственная цена WB':'Цена сравнения из источника Ozon',warnings:['Цена сравнения: '+helpMoney(c.index.external_price),'Дата сравнения этим ответом не передана.',...(index!==null?['Сценарный индекс: '+index.toFixed(2)]:[])]}}}/></dt><dd><Badge tone={c.index.value>1.0?'warning':'success'}>{c.index.value.toFixed(2).replace('.',',')}</Badge>{index!==null&&Math.abs(index-c.index.value)>=0.005&&<> → <Badge tone={index>1.005?'warning':'success'}>{index.toFixed(2).replace('.',',')}</Badge></>}<small>{index!==null&&index<=1.005?'цена не выше, чем на других площадках':`самая низкая цена на других площадках ${money(c.index.external_price)}${c.index.external_source==='own'?' — ваша цена на WB':''}`}</small></dd></>}
  </dl>
  {c.actions.length>0&&<p className="fat-muted fat-footnote">Товар в акциях Ozon: {c.actions.join(', ')}. Цена в акции может отличаться.</p>}
 </section>;}
function Product({sku}:{sku:string}){const user=useSession();const [prices,setPrices]=useState<Record<string,number>>({});const [note,setNote]=useState('');const pending=useRef(false);
 const query=useQuery({queryKey:['price-preview',sku],queryFn:()=>api<Preview>('/v2/sales/prices/'+encodeURIComponent(sku)+'/preview')});
 const task=useMutation({mutationFn:({provider,price,note}:{provider:string;price:number;note:string})=>api<{task_id:string;title:string}>('/v2/sales/prices/'+encodeURIComponent(sku)+'/task','POST',{provider,price,note})});
 const status=(task.error as {status?:number}|null)?.status,uncertain=!!task.error&&(!status||status===408||status>=500);
 useFormGuard({prices,note},task.isPending,!!task.data,uncertain);
 const weeks=useMemo(()=>weekColumns(query.data?.channels??[]),[query.data]);
 if(query.isPending)return <Skeleton/>;if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
  const d=query.data;if(!d.channels.length)return <EmptyState title="Нет данных для предпросмотра" description="Проверьте сопоставление предложений и загрузку цен и отчётов площадок." href="/settings/integrations" label="Подключения"/>;
 const price=(c:Channel)=>prices[c.offer_id??c.provider]??Number(c.current_price);
 const wb=d.channels.find(c=>c.provider==='wb');
  const index=(c:Channel)=>priceIndex(c,price(c),wb,wb?price(wb):undefined);
 const valid=(v:number)=>Number.isInteger(v)&&v>=1&&v<=1000000;
 const changed=d.channels.filter(c=>c.complete!==false&&d.channels.filter(x=>x.provider===c.provider).length===1&&valid(price(c))&&price(c)!==Number(c.current_price));const canWrite=user.permissions.includes('sales.write');
 return <>
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <div className="fat-product-cell fat-preview-title">{d.photo_url?<Image src={d.photo_url} alt="" width={48} height={48} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+d.id+'/economics'}>{d.name}</Link><small>{d.code} · <Link className="fat-link" href="/sales/prices/preview">другой товар</Link></small></div></div>
  {!d.finance&&<p className="fat-notice">Себестоимость не указана — показываем, сколько площадка перечислит с продажи, а не прибыль. Указать — <Link className="fat-link" href="/finance/unit">Финансы → Юнит-экономика</Link>.</p>}
  <div className="fat-price-cards">{d.channels.map(c=><ChannelCard key={c.offer_id??c.provider} c={c} price={price(c)} disabled={task.isPending||uncertain} setPrice={v=>{task.reset();setPrices({...prices,[c.offer_id??c.provider]:v})}} index={index(c)}/>)}</div>
  {changed.length>0&&canWrite&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-price-preview.84ef3d4c'}}>Передать изменение</HelpHeading><p className="fat-muted">Сайт не меняет цены на площадках сам. Задача уйдёт менеджеру маркетплейсов: он поставит цену в кабинете, а сайт увидит её при следующей загрузке цен.</p>
   <label>Комментарий<input disabled={task.isPending||uncertain} value={note} maxLength={300} onChange={e=>{task.reset();setNote(e.target.value)}} placeholder="Например: выровнять индекс Ozon"/></label>
   <div className="fat-row">{changed.map(c=><Button key={c.provider} disabled={task.isPending||uncertain} onClick={async()=>{if(pending.current||uncertain)return;pending.current=true;try{await task.mutateAsync({provider:c.provider,price:price(c),note})}catch{/* Error is displayed with the draft. */}finally{pending.current=false}}}>Задача: {c.name} {money(c.current_price)} → {money(price(c))}</Button>)}</div>
   {uncertain&&<p className="fat-notice">Результат создания задачи неизвестен. <Link className="fat-link" href="/tasks?view=open" target="_blank">Проверьте задачи</Link> перед повтором.</p>}
   {task.data&&<p className="fat-notice">Задача создана: <Link className="fat-link" href={'/tasks/'+task.data.task_id}>{task.data.title}</Link></p>}{task.error&&<ErrorState error={task.error}/>}</section>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-price-preview.3f290e3d'}}>Цена и продажи по неделям</HelpHeading></div><DataTable data={[...d.history].reverse()} columns={weeks} label="Предпросмотр цены" stickyColumn="week" cards="sales" sortable={false} rowId={w=>w.since} empty="Продаж по неделям ещё нет."/>
   <p className="fat-muted fat-footnote" style={{padding:'0 16px 12px'}}>Средняя цена продавца по фактическим продажам. По неделям, когда цена менялась, видно, как на это реагировали продажи.</p></section>
 </>;}
export function PricePreview({sku}:{sku:string|null}){const user=useSession(),path=usePathname();
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 return <div className={styles.workspace}><Link className="fat-button fat-button-secondary" href="/sales/prices">← Цены</Link><EntityHeader title="Изменение цены" description="Что изменит новая цена: сколько получим с продажи, сколько нужно продавать и как Ozon оценит цену"/><Tabs active={path} items={tabs}/>
  {sku?<Product key={sku} sku={sku}/>:<Picker/>}</div>;}

import {helpMoney} from '../../lib/contextHelp';
