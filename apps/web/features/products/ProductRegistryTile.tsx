'use client';
import {useEffect,useRef,useState,type CSSProperties} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {Ellipsis,Package,TriangleAlert} from 'lucide-react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Badge} from '../../ui';
import {Sparkline} from '../../ui/KpiRow';
import {useSession} from '../workspace/AppShell';
import {ProductTaskDialog} from './ProductTask';
import type {Product} from './types';
import own from './ProductRegistry.module.css';
type Range={since:string;until:string};
type Daily={day:string;provider:string;units:number}[];
const days=(range:Range)=>Math.round((Date.parse(range.until)-Date.parse(range.since))/86400000)+1;
function MetricLink({href}:{href:string}){return <Link className={own.metricLink} href={href} tabIndex={-1} aria-hidden="true"><span className="fat-sr">Открыть товар</span></Link>}
export function ProductSalesTrend({product,range,href}:{product:Product;range:Range;href?:string}){
 const ref=useRef<HTMLDivElement>(null),[visible,setVisible]=useState(false),span=days(range),beforeEnd=new Date(Date.parse(range.since)-86400000).toISOString().slice(0,10),beforeStart=new Date(Date.parse(range.since)-span*86400000).toISOString().slice(0,10);
 useEffect(()=>{const element=ref.current;if(!element)return;if(typeof IntersectionObserver==='undefined'){queueMicrotask(()=>setVisible(true));return}const observer=new IntersectionObserver(entries=>{if(entries.some(entry=>entry.isIntersecting)){setVisible(true);observer.disconnect()}},{rootMargin:'200px'});observer.observe(element);return()=>observer.disconnect()},[]);
 const enabled=visible&&product.sales_complete&&product.unit_factor_confirmed;
 const daily=useQuery({queryKey:['product-tab',product.id,'sales','&since='+range.since+'&until='+range.until],queryFn:({signal})=>api<{daily:Daily}>('/v2/products/'+encodeURIComponent(product.id)+'/sales?since='+range.since+'&until='+range.until,'GET',undefined,{signal}),enabled});
 const baseline=useQuery({queryKey:['product',product.id,'&since='+beforeStart+'&until='+beforeEnd],queryFn:({signal})=>api<Product>('/v2/products/'+encodeURIComponent(product.id)+'/summary?since='+beforeStart+'&until='+beforeEnd,'GET',undefined,{signal}),enabled});
 const rows=Array.isArray(daily.data?.daily)?daily.data.daily:undefined;
 const totals=new Map<string,number>();for(const row of rows??[])totals.set(row.day,(totals.get(row.day)??0)+Number(row.units));
 const trend=rows?.length?Array.from({length:span},(_,index)=>totals.get(new Date(Date.parse(range.since)+index*86400000).toISOString().slice(0,10))??0):undefined;
 const previous=baseline.data,change=previous?.sales_complete&&previous.unit_factor_confirmed&&product.units!==null&&previous.units!==null&&previous.units>0?Math.round((product.units-previous.units)*1000/previous.units)/10:null;
 return <div ref={ref} className={own.salesTrend} data-help-anchor>{href&&<MetricLink href={href}/>}<div className={own.salesValue}><span>Продажи<ContextHelp help={{id:'product.tile-sales',context:{value:product.units,unit:'number',...range,complete:product.sales_complete,source:'Связанные предложения WB и Ozon',warnings:product.unit_factor_confirmed?[]:['Единицы упаковки не подтверждены.']}}}/><span className={own.trendPeriod}>· {span} дней</span></span><strong>{number(product.units)} <small>шт.</small></strong></div>{trend&&<div className={own.trendGraphic} data-help-anchor>{href&&<MetricLink href={href}/>}<Sparkline values={trend} label={'Продажи по дням: '+product.name}/><ContextHelp help={{id:'product.tile-trend',context:{...range,complete:product.sales_complete}}}/></div>}{change!==null&&<small className={own.delta} data-help-anchor data-change={change>=0?'up':'down'}>{href&&<MetricLink href={href}/>}{change>0?'+':''}{number(change)} % к прошлому периоду<ContextHelp help={{id:'product.tile-trend',context:{value:change,unit:'percent',...range,warnings:['Предыдущий интервал: '+beforeStart+' — '+beforeEnd+'.']}}}/></small>}{!product.sales_complete?<small>Продажи загружены не полностью</small>:!product.unit_factor_confirmed?<small>Уточните единицы продажи</small>:daily.error||baseline.error?<small>История продаж недоступна</small>:null}</div>;
}
export function ProductActions({product,href}:{product:Product;href:string}){
 const user=useSession(),menu=useRef<HTMLDetailsElement>(null),[open,setOpen]=useState(false);
 const offers=useQuery({queryKey:['product-tab',product.id,'channels',''],queryFn:({signal})=>api<{id:string;provider:string;external_sku:string}[]>('/v2/products/'+encodeURIComponent(product.id)+'/channels','GET',undefined,{signal}),enabled:open});
 useEffect(()=>{const host=menu.current;if(!host)return;
  const place=()=>{if(!host.open)return;const panel=host.querySelector<HTMLElement>('nav'),trigger=host.querySelector('summary');if(!panel||!trigger)return;const rect=trigger.getBoundingClientRect();panel.style.position='fixed';panel.style.maxHeight='calc(100dvh - 32px)';panel.style.overflowY='auto';panel.style.top=Math.max(16,Math.min(rect.bottom+6,innerHeight-panel.offsetHeight-16))+'px';panel.style.left=Math.max(16,Math.min(rect.right-panel.offsetWidth,innerWidth-panel.offsetWidth-16))+'px';panel.style.right='auto'};
  place();const dismiss=(event:Event)=>{if(!host.contains(event.target as Node))host.open=false};host.addEventListener('toggle',place);document.addEventListener('pointerdown',dismiss);window.addEventListener('resize',place);window.addEventListener('scroll',place,true);return()=>{host.removeEventListener('toggle',place);document.removeEventListener('pointerdown',dismiss);window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true)};
 },[offers.data]);
 const linked=Array.isArray(offers.data)?offers.data.filter(offer=>['wb','ozon'].includes(offer.provider)&&/^\d+$/.test(offer.external_sku)):[];
 return <details ref={menu} className={own.cardMenu} onToggle={event=>setOpen(event.currentTarget.open)} onKeyDown={event=>{if(event.key==='Escape'){event.currentTarget.open=false;event.currentTarget.querySelector('summary')?.focus()}}}><summary aria-label={'Действия с товаром: '+product.name}><Ellipsis size={18} aria-hidden="true"/></summary><nav aria-label={'Действия товара: '+product.name} onClick={event=>{if((event.target as HTMLElement).closest('button,a')&&menu.current?.open){menu.current.open=false;menu.current.querySelector('summary')?.focus()}}}>
  {user.permissions.includes('tasks.write')&&<ProductTaskDialog ids={[product.id]} label="Создать задачу"/>}
  {user.permissions.includes('sales.read')&&<Link href={'/sales/prices/preview?sku='+encodeURIComponent(product.id)}>Изменить цену</Link>}
  {linked.map(offer=><a key={offer.id} href={offer.provider==='wb'?'https://www.wildberries.ru/catalog/'+offer.external_sku+'/detail.aspx':'https://www.ozon.ru/product/'+offer.external_sku+'/'} target="_blank" rel="noreferrer">Открыть на {channelName(offer.provider)}</a>)}
  {offers.isFetching&&<small role="status">Загружаем ссылки площадок…</small>}{offers.error&&<small>Не удалось загрузить ссылки</small>}{offers.isSuccess&&!linked.length&&<small>Нет связанных предложений площадок</small>}
  <Link href={href}>Открыть товар</Link>
 </nav></details>;
}
export const productChannels=(product:Product)=>(['wb','ozon','ym'] as const).filter(provider=>!!product.channels[provider]);
export const channelName=(provider:string)=>provider==='wb'?'WB':provider==='ym'?'Яндекс Маркет':'Ozon';
export function Missing(){return <span className={own.missing}>—</span>}
export function ChannelChips({product}:{product:Product}){return <span className={own.channels}>{productChannels(product).map(provider=><Badge key={provider} tone={provider}>{provider==='ym'?<><span aria-hidden="true" title="Яндекс Маркет">ЯМ</span><span className="fat-sr">Яндекс Маркет</span></>:channelName(provider)}</Badge>)}</span>}
export function ProductName({product:p,href}:{product:Product;href:string}){
 return <div className={own.nameCell}>{p.photo_url?<Image className={own.thumb} src={p.photo_url} alt="" width={36} height={36} unoptimized/>:<span className={own.thumb} aria-hidden="true"/>}<div className={own.nameText}><Link className={'fat-link '+own.name} href={href} title={p.name}>{p.name}</Link><div className={own.sub}><span>{p.code}</span><ProductIssue product={p}/></div></div></div>;
}
export function ProductIssue({product,href}:{product:Product;href?:string}){
 const issues=product.attention??[],issue=issues.find(item=>item.tone==='error')??issues.find(item=>item.tone==='warning')??issues[0];
 return issue?<p className={own.issueLine} data-help-anchor data-tone={issue.tone} title={issues.map(item=>item.label).join(' · ')}>{href&&<MetricLink href={href}/>}<TriangleAlert size={14} aria-hidden="true"/><span>{issue.label}</span><ContextHelp help={{id:'product.issues',context:{warnings:issues.map(item=>item.detail||item.label)}}}/>{issues.length>1&&<small>+{issues.length-1}</small>}</p>:null;
}
export function ProductTile({product:p,href,range,selectable,selected,onSelected,finance}:{product:Product;href:string;range:Range;selectable:boolean;selected:boolean;onSelected:(selected:boolean)=>void;finance:boolean}){
 const coverage=p.days_stock===null?'unknown':Number(p.days_stock)<14?'low':Number(p.days_stock)<21?'medium':'high';
 return <article data-ui="record-card" data-sku={p.id} className={own.productCard} data-selected={selected}>
  <div className={own.media}>{p.photo_url?<Image src={p.photo_url} alt="" width={480} height={360} unoptimized/>:<Package size={40} aria-label={p.category||'Товар'}/>}</div>
  <div className={own.cardControls}><ProductActions product={p} href={href}/>{selectable&&<label><input type="checkbox" aria-label={'Выбрать: '+p.name} checked={selected} onChange={event=>onSelected(event.target.checked)}/></label>}</div>
  <div className={own.cardBody}><h3><Link className={own.title} href={href} title={p.name}>{p.name}</Link></h3><div className={own.identityMeta}><span className={own.code}>Артикул {p.code}</span><ChannelChips product={p}/></div>
   <ProductIssue product={p} href={href}/>
   <ProductSalesTrend product={p} range={range} href={href}/>
   <div className={own.stockCover} data-help-anchor data-coverage={coverage}><MetricLink href={href}/><span>Запас<ContextHelp help={{id:'product.tile-cover',context:{value:p.days_stock,unit:'number',...range,complete:p.stock_complete,warnings:['Остатки обновлены: '+p.updated_at]}}}/><strong>{p.days_stock===null?'—':number(p.days_stock)+' дн.'}</strong></span><div className={own.stockTrack} style={{'--cover':p.days_stock===null?'0%':Math.max(0,Math.min(100,Number(p.days_stock)/30*100))+'%'} as CSSProperties}><i/></div><small>{p.days_stock===null?'Для расчёта не хватает данных':number(p.stock)+' шт.'}{!p.stock_complete&&p.days_stock!==null?' · источники неполные':''}</small></div>
   {finance&&<div className={own.revenue} data-help-anchor><MetricLink href={href}/><span>Выручка<ContextHelp help={{id:'product.tile-revenue',context:{value:p.revenue,unit:'money',...range,complete:p.sales_complete,rounding:true}}}/></span><strong>{money(p.revenue)}</strong></div>}
  </div>
 </article>;
}

import {ContextHelp} from '../../ui/ContextHelp';
