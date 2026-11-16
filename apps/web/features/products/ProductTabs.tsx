'use client';
import {taskDeadline,undatedLast} from '../../lib/taskDeadline';
import {useMemo} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {DiscussionThread} from '../../components/DiscussionThread';
import {useSession} from '../workspace/AppShell';
import {CostInput} from '../finance/Finance';
import type {Product} from './types';
import {ResponsiveContainer,BarChart,Bar,XAxis,YAxis,Tooltip,CartesianGrid} from 'recharts';
import {money,number,timestamp} from '../../lib/format';
import {Badge,EmptyState,Skeleton,ErrorState,Stars} from '../../ui';
import {ProductTaskDialog} from './ProductTask';
import {ProductDuplicates} from './Duplicates';
import {PROVIDER_COLORS,Delta,change} from '../sales/Sales';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import ov from './ProductOverview.module.css';
import t from './ProductTabs.module.css';
import type {ColumnDef} from '@tanstack/react-table';
type Channel={units:number|null;returns:number|null;revenue?:string};
type Week={since:string;until:string;channels:Record<string,Channel>};
type Stock={providers:{provider:string;total:number|null;warehouses:{name:string;units:number|null}[];empty:number;updated_at:string|null}[];missing:string[]};
const NAMES:Record<string,string>={wb:'Wildberries',ozon:'Ozon',ym:'Яндекс Маркет'};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
type Step={openCount:number;cartCount:number;orderCount:number;orderSum:number;buyoutCount:number;to_cart:number|null;to_order:number|null};
export type Funnel={until:string;nm_ids:string[];rating:number|null;now:Step;before:Step};
// WB funnel for the last full week against the one before.
function FunnelPanel({f}:{f:Funnel}){const steps:[string,number,number,string|null,string|null][]=[
  ['Открыли карточку',f.now.openCount,f.before.openCount,null,null],
  ['Положили в корзину',f.now.cartCount,f.before.cartCount,f.now.to_cart===null?null:number(f.now.to_cart)+' % открытий',f.before.to_cart===null?null:number(f.before.to_cart)+' %'],
  ['Заказали',f.now.orderCount,f.before.orderCount,f.now.to_order===null?null:number(f.now.to_order)+' % корзин',f.before.to_order===null?null:number(f.before.to_order)+' %']];
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-tabs.5d25e71c'}}>Воронка WB за неделю</HelpHeading><p className="fat-muted">7 дней до {short(f.until)} против 7 дней до этого, по данным WB{f.rating?` · оценка карточки WB ${number(f.rating)} из 10`:''}.</p>
  <dl className="fat-econ">{steps.map(([label,now,before,conv,convBefore])=><div key={label}><dt>{label}</dt><dd><strong>{number(now)}</strong> <Delta value={before?change(now,before):null}/>{conv&&<small>{conv}{convBefore?` · было ${convBefore}`:''}</small>}</dd></div>)}</dl></section>;}
const units=(w:Week)=>Object.values(w.channels).some(c=>c.units===null)?null:Object.values(w.channels).reduce((s,c)=>s+(c.units??0),0);
/** Weekly sales, newest first; revenue only when the finance report has it. */
function weekColumns(providers:string[],finance:boolean):ColumnDef<Week>[]{return [
 {id:'week',header:'Неделя',meta:{help:{id:'products-product-tabs.9207563d'}},cell:({row:{original:w}})=><>{short(w.since)} — {short(w.until)}</>},
 ...providers.map((p):ColumnDef<Week>=>({id:'p-'+p,header:`${NAMES[p]??p}, шт.`,meta:{numeric:true,help:{id:'products-product-tabs.ecc3859d'}},cell:({row:{original:w}})=>number(w.channels[p]?w.channels[p].units:0)})),
 {id:'units',header:'Всего, шт.',meta:{numeric:true,help:{id:'products-product-tabs.05934804'}},cell:({row:{original:w}})=><strong>{number(units(w))}</strong>},
 {id:'returns',header:'Возвраты',meta:{numeric:true,help:{id:'products-product-tabs.74a7af05'}},cell:({row:{original:w}})=>number(Object.values(w.channels).some(c=>c.returns===null)?null:Object.values(w.channels).reduce((s,c)=>s+(c.returns??0),0))},
 ...(finance?[{id:'revenue',header:'Выручка',meta:{numeric:true,help:{id:'products-product-tabs.84a44d44'}},cell:({row:{original:w}}:{row:{original:Week}})=>money(Object.values(w.channels).reduce((s,c)=>s+Number(c.revenue??0),0))} satisfies ColumnDef<Week>]:[]),
];}
export function ProductSales({id,weeks,funnel}:{id:string;weeks:Week[];funnel?:Funnel|null}){
 const providers=useMemo(()=>[...new Set(weeks.flatMap(w=>Object.keys(w.channels)))].sort().reverse(),[weeks]);
 const finance=providers.some(p=>weeks.some(w=>w.channels[p]?.revenue!==undefined)),columns=useMemo(()=>weekColumns(providers,finance),[providers,finance]);
 if(!providers.length)return <EmptyState title="Продаж за 8 недель нет" description="Площадки не прислали продаж этого товара. Проверьте связи с предложениями и загрузки." href={'/products/'+id+'/channels'} label="Маркетплейсы товара"/>;
 const last=weeks[weeks.length-1],before=weeks.slice(-4,-1);const usual=before.some(w=>units(w)===null)?null:before.reduce((s,w)=>s+(units(w)??0),0)/3;
 return <>
 <div className="fat-kpis">
  <article className="fat-kpi fat-kpi-main"><span>Последняя неделя · {short(last.since)} — {short(last.until)}</span><strong>{number(units(last))} шт.</strong><small><Delta value={usual&&units(last)!==null?change(units(last)!,usual):null}/> к обычной неделе ({number(usual===null?null:Math.round(usual))} шт.)</small></article>
  {providers.map(p=>{const now=last.channels[p]?last.channels[p].units:0,avg=before.some(w=>w.channels[p]?.units===null)?null:before.reduce((s,w)=>s+(w.channels[p]?.units??0),0)/3;return <article className="fat-kpi" key={p}><span>{NAMES[p]??p}</span><strong>{number(now)} шт.</strong><small><Delta value={avg&&now!==null?change(now,avg):null}/> · обычно {number(avg===null?null:Math.round(avg))}</small></article>;})}
 </div>
 <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-tabs.b8779710'}}>По неделям</HelpHeading><div className="fat-legend">{providers.map(p=><span key={p}><i style={{background:PROVIDER_COLORS[p]}}/>{NAMES[p]}</span>)}</div>
  <div className="fat-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={weeks.map(w=>({week:short(w.since),...Object.fromEntries(providers.map(p=>[p,w.channels[p]?w.channels[p].units:0]))}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="var(--chart-grid)"/><XAxis dataKey="week" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={40} allowDecimals={false}/><Tooltip formatter={(v,name)=>[number(Number(v))+' шт.',NAMES[String(name)]??String(name)]}/>{providers.map((p,i)=><Bar key={p} dataKey={p} stackId="s" fill={PROVIDER_COLORS[p]} radius={i===providers.length-1?[3,3,0,0]:0}/>)}</BarChart></ResponsiveContainer></div>
 </section>
 <section className="fat-panel fat-flush"><DataTable data={[...weeks].reverse()} columns={columns} label="Продажи товара по неделям" stickyColumn="week" cards="sales" stickyHeader={false} sortable={false} rowId={w=>w.since}/></section>
 {funnel&&<FunnelPanel f={funnel}/>}
 <details className={'fat-panel '+t.tips}><summary>Если продажи падают — что проверить</summary><ul className="fat-checklist">
  <li><Link className="fat-link" href={'/products/'+id+'/stock'}>Остаток на складах площадок</Link><small>Товар мог закончиться на части складов — покупателям дальше везти, и площадка показывает его реже.</small></li>
  <li><Link className="fat-link" href="/sales/prices">Цена и участие в акциях</Link><small>Сравните цену с прошлой неделей и с конкурентами.</small></li>
  <li><Link className="fat-link" href="/sales/reviews">Свежие отзывы и рейтинг</Link><small>Несколько плохих отзывов подряд заметно снижают продажи.</small></li>
  <li><Link className="fat-link" href="/sales/ads">Реклама WB</Link><small>Сколько потрачено на товар за неделю и сколько заказов принесла реклама. Рекламу Ozon сайт пока не загружает.</small></li>
 </ul></details>
 </>;}
export function ProductStock({id,data}:{id:string;data:Stock}){
 const maxStock=Math.max(1,...data.providers.flatMap(provider=>provider.warehouses.map(warehouse=>warehouse.units??0)));
 if(!data.providers.length)return <EmptyState title="Остатки не загружены" description={data.missing.length?`Нет данных по ${data.missing.map(p=>NAMES[p]??p).join(', ')}: у подключения нет доступа к остаткам.`:'Товар не связан с предложениями площадок.'} href={data.missing.length?'/settings/integrations':'/products/'+id+'/channels'} label={data.missing.length?'Подключения':'Маркетплейсы товара'}/>;
 return <>
 {data.providers.some(p=>p.total===null)&&<p className="fat-notice">Количество в учётных единицах неизвестно. <Link className="fat-link" href={'/products/'+id+'/channels'}>Проверить комплектацию</Link></p>}
 <div className="fat-kpis">{data.providers.map(p=><article className="fat-kpi" key={p.provider}><span>{NAMES[p.provider]??p.provider}</span><strong>{number(p.total)} шт.</strong><small>на {p.warehouses.length} складах{p.empty?` · пусто на ${p.empty}`:''} · {timestamp(p.updated_at)}</small></article>)}
  {data.missing.map(p=><article className="fat-kpi" key={p}><span>{NAMES[p]??p}</span><strong>нет данных</strong><small><Link className="fat-link" href="/settings/integrations">нет доступа к остаткам</Link></small></article>)}</div>
 <section className="fat-panel fat-flush" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'products-product-tabs.64cddf71'}}>Склады с остатком</HelpHeading><span className="fat-muted">Единая шкала · шт.</span></div>
  {data.providers.map(p=><div className={t.group} key={p.provider}><h3><i style={{background:PROVIDER_COLORS[p.provider]}} aria-hidden="true"/>{NAMES[p.provider]??p.provider}</h3>
  {p.warehouses.length?<ul className={"fat-warehouses "+t.warehouses}>{p.warehouses.map(w=><li key={w.name}><span>{w.name}</span><i style={{width:Math.max(0,w.units??0)*100/maxStock+'%',background:PROVIDER_COLORS[p.provider]}}/><strong>{number(w.units)} шт.</strong></li>)}</ul>:<p className={t.empty}>Товара нет ни на одном складе.</p>}</div>)}
 </section>
 </>;}
type Price={offer_id?:string;account?:string;external_sku?:string;unit_cost?:string|null;unit_factor_confirmed?:boolean;next_action?:{label:string;href:string}|null;provider:string;units:number;units_before:number;seller_price:string|null;previous_price:string|null;price_change:number|null;buyer_price:string|null;marketplace_discount:number|null;payout:string|null;payout_share:number|null;includes_logistics:boolean;cost?:string|null;version?:number;profit?:string|null;margin?:number|null;current_price?:string|null;promo_price?:string|null;commission_percent?:number|null;price_index?:string|null;price_index_label?:string|null;index_value?:number|null;external_price?:string|null;external_source?:string|null;actions?:string[]};
export function ProductEconomics({id}:{id:string}){const user=useSession();const canEdit=user.permissions.includes('catalog.write')||user.roles.includes('finance');
 const allowedPrices=user.permissions.includes('sales.read');
 const query=useQuery({queryKey:['sales-prices',id],queryFn:()=>api<{items:Price[]}>('/v2/sales/prices?sku_id='+encodeURIComponent(id)),enabled:allowedPrices});
 if(!allowedPrices)return <EmptyState title="Нет доступа к ценам" description="Экономика товара видна ролям с доступом к продажам."/>;
 if(query.isPending)return <Skeleton/>;if(query.error)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const items=query.data.items;if(!items.length)return <EmptyState title="Продаж за 4 недели нет" description="Экономика считается по фактическим продажам на площадках."/>;
 const finance=items.some(p=>'cost' in p);const version=items.find(p=>p.version)?.version;const cost=items.find(p=>p.unit_cost!=null)?.unit_cost??items.find(p=>p.cost!=null)?.cost??null;
 return <>{finance&&<section className="fat-panel fat-cost-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-tabs.86eb4960'}}>Себестоимость единицы</HelpHeading>{canEdit&&version?<CostInput id={id} version={version} value={cost}/>:<strong>{cost!=null?money(cost):'не указана'}</strong>}<small className="fat-muted">Закупочная цена одной штуки товара. Для наборов умножается на число штук в предложении.</small></section>}
 <div className="fat-grid">{items.map(p=><section className="fat-panel" key={p.offer_id??p.provider}><HelpHeading as="h2" help={{id:'products-product-tabs.833b14c0'}}><Badge tone={p.provider}>{NAMES[p.provider]??p.provider}</Badge> {number(p.units)} ед. предложения за неделю{p.account&&' · '+p.account}{p.external_sku&&' · '+p.external_sku}</HelpHeading>{p.next_action&&<p><Link className="fat-link" href={p.next_action.href}>{p.next_action.label}</Link></p>}
  <dl className="fat-econ">
   <div><dt>Цена продавца<ContextHelp help={{id:'products-product-tabs.2afabe3e'}}/></dt><dd>{money(p.seller_price)}{p.price_change!==null&&Math.abs(p.price_change)>=1&&<small>{p.price_change>0?'+':''}{number(p.price_change)} % к трём неделям до этого</small>}</dd></div>
   {p.current_price&&<div><dt>Цена сейчас на площадке<ContextHelp help={{id:'products-product-tabs.99c34a4c'}}/></dt><dd>{money(p.current_price)}{p.promo_price&&p.promo_price!==p.current_price&&<small>с акциями {money(p.promo_price)}</small>}{p.commission_percent!=null&&<small>комиссия {p.commission_percent} %</small>}{p.actions&&p.actions.length>0&&<small title={p.actions.join(', ')}>в акциях: {p.actions.length}</small>}</dd></div>}
   {p.price_index&&<div><dt>Индекс цены Ozon<ContextHelp help={{id:'products-product-tabs.07e8876d',context:{provider:'Ozon',source:p.external_source==='own'?'Собственная цена WB':'Внешняя цена сравнения',warnings:[p.price_index_label??'Категория индекса не передана',...(p.external_price?['Цена сравнения: '+money(p.external_price)]:[])]}}}/></dt><dd><Badge tone={p.price_index==='RED'?'error':p.price_index==='YELLOW'?'warning':'success'}>{p.price_index_label}</Badge>{p.external_price&&<small>{p.external_source==='own'?'ваш WB':'другая площадка'}: покупатель платит {money(p.external_price)}</small>}{(p.price_index==='RED'||p.price_index==='YELLOW')&&<small><Link className="fat-button fat-button-secondary" href="/sales/prices/index">что сделать →</Link></small>}</dd></div>}
   <div><dt>Платит покупатель<ContextHelp help={{id:'products-product-tabs.2dc6fbed'}}/></dt><dd>{money(p.buyer_price)}{p.marketplace_discount!==null&&<small>скидка площадки {number(p.marketplace_discount)} %</small>}</dd></div>
   <div><dt>Удерживает площадка<ContextHelp help={{id:'products-product-tabs.ceebe88f'}}/></dt><dd>{p.seller_price&&p.payout?money(Number(p.seller_price)-Number(p.payout)):'—'}<small>{p.includes_logistics?'комиссия и доставка':'комиссия, без логистики'}</small></dd></div>
   <div><dt>Получаем с 1 шт.<ContextHelp help={{id:'products-product-tabs.e8f4049e'}}/></dt><dd><strong>{money(p.payout)}</strong>{p.payout_share!==null&&<small>{number(p.payout_share)} % цены</small>}</dd></div>
   {finance&&<><div><dt>Себестоимость<ContextHelp help={{id:'products-product-tabs.24993fca'}}/></dt><dd>{p.cost!=null?money(p.cost):'—'}</dd></div><div className="fat-econ-result"><dt>Прибыль с 1 шт.<ContextHelp help={{id:'products-product-tabs.8b437ed3'}}/></dt><dd>{p.profit!=null?<strong className={Number(p.profit)<0?'fat-negative':''}>{money(p.profit)}</strong>:p.unit_factor_confirmed===false?'Проверить комплектацию':p.cost==null?'Укажите себестоимость':<><span>Недостаточно данных для расчёта</span><small>{p.units===0?'За неделю нет продаж.':'Источник не передал результат расчёта.'}</small></>}{p.margin!==null&&p.margin!==undefined&&<small>маржа {number(p.margin)} %</small>}</dd></div></>}
  </dl></section>)}</div></>;}
type Rating={average:string|null;count:number;distribution:Record<string,number>;waiting:number;latest:{id:string;rating:number;text:string;day:string;channel:string;safety_flag:boolean}[]};
type TaskRow={id:string;title:string;source_name:string;due_at:string|null;bucket:string|null;overdue_days:number;href:string|null;link_label:string|null;closed_at?:string;closed_how?:string|null;status:string};
// Open tasks about the product, and what was resolved lately: the product's recent problems.
function ProductTasks({id}:{id:string}){const query=useQuery({queryKey:['product-tasks',id],queryFn:()=>api<{open:TaskRow[];closed:TaskRow[];closed_total:number;days:number}>('/v2/products/'+id+'/tasks')});
 return <section className="fat-panel" data-help-anchor><div className="fat-row" style={{justifyContent:'space-between',margin:0}}><HelpHeading as="h2" help={{id:'products-product-tabs.90f38f43'}}>Задачи по товару</HelpHeading><ProductTaskDialog ids={[id]} label="Поставить задачу"/></div>{query.isPending?<Skeleton/>:query.error||!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
  {query.data.open.length?<ul className="fat-list">{[...query.data.open].sort(undatedLast).map(t=><li key={t.id}><Link className="fat-link" href={'/tasks/'+t.id}>{t.title}</Link><small>{t.source_name} · {t.due_at!==null&&t.bucket==='overdue'?<span className="fat-negative">{t.overdue_days?`просрочена на ${t.overdue_days} дн.`:'просрочена сегодня'}</span>:t.due_at===null?'Без срока':'срок '+taskDeadline(t.due_at)}{t.href&&<> · <Link className="fat-link" href={t.href}>{t.link_label}</Link></>}</small></li>)}</ul>:<p className="fat-muted">Открытых задач сейчас нет.</p>}
  <ProductSchedules id={id}/>
  {query.data.closed.length>0&&<details><summary>Решено за {query.data.days} дней: {query.data.closed_total}</summary><ul className="fat-list">{query.data.closed.map(t=><li key={t.id}><Link className="fat-link" href={'/tasks/'+t.id}>{t.title}</Link><small>{t.status==='done'?'закрыта':'отменена'} {timestamp(t.closed_at)}{t.closed_how?' · '+t.closed_how:''}</small></li>)}</ul>{query.data.closed_total>query.data.closed.length&&<small className="fat-muted">Показаны последние {query.data.closed.length}.</small>}</details>}
 </>}</section>;}
type Order={id:string;status:string;status_name:string;quantity:number;expected_on:string;supplier:string;late:boolean;href:string};
// Supplier orders still coming, with the expected date, and those received lately.
function ProductOrders({id}:{id:string}){const query=useQuery({queryKey:['product-orders',id],queryFn:()=>api<{coming:Order[];coming_units:number;received:Order[]}>('/v2/products/'+id+'/orders')});
 const day=(iso:string)=>new Date(iso+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long'});
 const line=(o:Order)=><li key={o.id}><Link className="fat-link" href={o.href}>{number(o.quantity)} шт.{o.supplier?' · '+o.supplier:''}</Link><small>{o.status_name} · {o.status==='received'?'ожидался ':'ожидается '}{day(o.expected_on)}{o.late&&<> · <span className="fat-negative">дата прошла</span></>}</small></li>;
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-tabs.9d622ce2'}}>Заказы поставщику</HelpHeading>{query.isPending?<Skeleton/>:query.error||!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
  {query.data.coming.length?<>{query.data.coming_units>0&&<p className="fat-muted">Едет и заказано: {number(query.data.coming_units)} шт.</p>}<ul className="fat-list">{query.data.coming.map(line)}</ul></>:<p className="fat-muted">Открытых заказов нет. <Link className="fat-link" href="/supply">Что заказать</Link></p>}
  {query.data.received.length>0&&<details><summary>Получено за 90 дней: {query.data.received.length}</summary><ul className="fat-list">{query.data.received.map(line)}</ul></details>}
 </>}</section>;}
// Repeating tasks about the product: what and how often.
function ProductSchedules({id}:{id:string}){const query=useQuery({queryKey:['product-schedules',id],queryFn:()=>api<{items:{id:string;title:string;described:string;role_name:string;active:boolean}[]}>('/v2/tasks/schedules?sku_id='+id)});
 const items=query.data?.items??[];if(!items.length)return null;
 return <p className="fat-muted" style={{margin:'8px 0 0'}}>Повторяется: {items.map((s,i)=><span key={s.id}>{i>0&&'; '}{s.title} — {s.active?s.described:'остановлено'}, {s.role_name.toLowerCase()}</span>)} · <Link className="fat-link" href="/tasks/recurring">Все повторяющиеся</Link></p>;}
// Data a person still has to fill in, and the tab where it is filled.
function ProductGaps({p}:{p:Product}){const user=useSession();const gaps=(p.attention??[]).filter(a=>a.key==='data'||a.key==='cost');if(!gaps.length)return null;
 const data=gaps.find(a=>a.key==='data'),cost=gaps.some(a=>a.key==='cost'),base='/products/'+p.id;
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-tabs.71de6c2e'}}>Что заполнить</HelpHeading><ul className="fat-list">
  {['штрихкод','категория','бренд'].some(f=>data?.detail?.includes(f))&&<li><Link className="fat-link" href={base+'/data'}>{[data?.detail?.includes('штрихкод')&&'Штрихкод (EAN)',data?.detail?.includes('категория')&&'категория',data?.detail?.includes('бренд')&&'бренд'].filter(Boolean).join(', ').replace(/^./,c=>c.toUpperCase())}</Link><small>заполнить данные этого товара</small></li>}
  {data?.detail?.includes('упаковка')&&<li><Link className="fat-link" href={base+'/channels'}>Сколько штук в карточке площадки</Link><small>без этого закупка не пересчитает продажи в штуки товара</small></li>}
  {cost&&user.permissions.includes('finance.read')&&<li><Link className="fat-link" href={base+'/economics'}>Себестоимость единицы</Link><small>без неё нет прибыли по товару</small></li>}
 </ul></section>;}
export function ProductOverview({p}:{p:Product}){const user=useSession();const reviews=user.permissions.includes('reviews.read');
 const sales=useQuery({queryKey:['product-tab',p.id,'sales-weeks'],queryFn:()=>api<{weeks:Week[]}>('/v2/products/'+p.id+'/sales')});
 const stock=useQuery({queryKey:['product-tab',p.id,'stock-view'],queryFn:()=>api<Stock>('/v2/products/'+p.id+'/stock')});
 const rating=useQuery({queryKey:['product-tab',p.id,'reviews'],queryFn:()=>api<Rating>('/v2/products/'+p.id+'/reviews'),enabled:reviews});
 const weeks=sales.data?.weeks??[];const providers=[...new Set(weeks.flatMap(w=>Object.keys(w.channels)))].sort().reverse();
 const last=weeks[weeks.length-1],usual=weeks.slice(-4,-1).some(w=>units(w)===null)?null:weeks.slice(-4,-1).reduce((s,w)=>s+(units(w)??0),0)/3,low=rating.data?.latest.filter(r=>r.rating<=3)??[];
 return <div className={'fat-overview '+ov.overview}>
  <div className={ov.full}><ProductDuplicates id={p.id}/><ProductGaps p={p}/></div>
  <div className={ov.col}>
  <section className={'fat-panel '+ov.sales} data-help-anchor><div className={ov.head}><HelpHeading as="h2" help={{id:'products-product-tabs.7ca09211'}}>Продажи по неделям</HelpHeading><Link className="fat-link" href={'/products/'+p.id+'/sales'}>Все продажи</Link></div>{sales.isPending?<Skeleton/>:weeks.length&&providers.length?<><p className="fat-overview-line"><strong>{number(units(last))} шт.</strong> за последнюю неделю · <Delta value={usual&&units(last)!==null?change(units(last)!,usual):null}/> к обычной ({number(usual===null?null:Math.round(usual))} шт.)</p>
   <div className="fat-chart fat-chart-small"><ResponsiveContainer width="100%" height="100%"><BarChart data={weeks.map(w=>({week:short(w.since),...Object.fromEntries(providers.map(x=>[x,w.channels[x]?.units??0]))}))} margin={{left:0,right:0,top:4,bottom:0}}><XAxis dataKey="week" tickLine={false} axisLine={false} fontSize={10}/><YAxis hide allowDecimals={false}/><Tooltip formatter={(v,name)=>[number(Number(v))+' шт.',NAMES[String(name)]??String(name)]}/>{providers.map((x,i)=><Bar key={x} dataKey={x} stackId="s" fill={PROVIDER_COLORS[x]} radius={i===providers.length-1?[3,3,0,0]:0}/>)}</BarChart></ResponsiveContainer></div></>:<p className="fat-muted">Продаж за 8 недель нет.</p>}</section>
  {reviews&&<section className={'fat-panel '+ov.rating} data-help-anchor><HelpHeading as="h2" help={{id:'products-product-tabs.606a0131'}}>Оценка покупателей</HelpHeading>{rating.isPending?<Skeleton/>:rating.data?.average?<><p className="fat-overview-line"><strong>{number(rating.data.average)} <Stars value={Number(rating.data.average)} size={13}/></strong> за 30 дней · {number(rating.data.count)} отзывов{rating.data.waiting>0&&<> · <Link className="fat-link" href="/sales/reviews">ждут ответа: {rating.data.waiting}</Link></>}</p>
   <ul className="fat-rating-bars">{[5,4,3,2,1].map(n=>{const c=rating.data!.distribution[String(n)]??0;return <li key={n}><span>{n} <Stars value={1} max={1} size={11}/></span><i style={{width:(rating.data!.count?c*100/rating.data!.count:0)+'%'}} className={n<=3?'fat-bar-bad':''}/><small>{c}</small></li>;})}</ul>
   {low.length>0&&<details className={ov.low} open={low.some(r=>r.safety_flag)}><summary>Отзывы с оценкой 3 и ниже: {low.length}</summary>{low.map(r=><blockquote key={r.id} className="fat-quote"><Stars value={r.rating}/> · {short(r.day)}{r.safety_flag&&' · безопасность продукта'}<br/>{r.text}</blockquote>)}</details>}</>:<p className="fat-muted">Отзывов за 30 дней нет.</p>}</section>}
  {user.permissions.includes('tasks.read')&&<div className={ov.tasks}><ProductTasks id={p.id}/></div>}
  </div>
  <div className={ov.col}>
  <section className={'fat-panel '+ov.stock} data-help-anchor><div className={ov.head}><HelpHeading as="h2" help={{id:'products-product-tabs.fee22b3e'}}>Наличие на складах площадок</HelpHeading><Link className="fat-link" href={'/products/'+p.id+'/stock'}>По складам</Link></div>{stock.isPending?<Skeleton/>:<ul className={'fat-list '+ov.stocks}>{stock.data?.providers.map(x=><li key={x.provider}><span><i style={{background:PROVIDER_COLORS[x.provider]}} aria-hidden="true"/>{NAMES[x.provider]??x.provider}</span><strong>{number(x.total)} шт.</strong>{x.total?<small>на {x.warehouses.length} складах · больше всего: {x.warehouses[0]?.name}</small>:<small className="fat-negative">нет в наличии</small>}</li>)}{stock.data?.missing.map(x=><li key={x}><span><i aria-hidden="true"/>{NAMES[x]??x}</span><span className={ov.none}>—</span><small>нет данных об остатках</small></li>)}</ul>}</section>
  {user.permissions.includes('procurement.read')&&<div className={ov.orders}><ProductOrders id={p.id}/></div>}
  <section className={'fat-panel '+ov.notes} data-help-anchor><HelpHeading as="h2" help={{id:'products-product-tabs.85305065'}}>Заметки команды</HelpHeading><DiscussionThread kind="product" identity={p.id} user={user}/></section>
  </div>
 </div>;}
