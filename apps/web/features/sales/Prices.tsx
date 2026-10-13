'use client';
import {useMemo,useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {CostInput} from '../finance/Finance';
type Item={id:string;code:string;name:string;photo_url:string|null;provider:string;units:number;units_before:number;recent:boolean;seller_price:string|null;previous_price:string|null;price_change:number|null;buyer_price:string|null;marketplace_discount:number|null;payout:string|null;payout_share:number|null;includes_logistics:boolean;cost?:string|null;version?:number;profit?:string|null;margin?:number|null;current_price:string|null;list_price?:string|null;promo_price?:string|null;seller_discount?:number|null;commission_percent?:number|null;price_index?:string|null;price_index_label?:string|null;actions?:string[]};
type Overview={since:string;until:string;before_since:string;items:Item[];current_loaded?:boolean};
const INDEX_TONE:Record<string,string>={SUPER:'success',GREEN:'success',YELLOW:'warning',RED:'error'};
const NAMES:Record<string,string>={wb:'WB',ozon:'Ozon'};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
const pct=(v:number|null|undefined)=>v===null||v===undefined?'—':number(v)+' %';
function Cell({p}:{p:Item}){return <div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link href={'/products/'+p.id}>{p.name}</Link><small><Badge tone={p.provider}>{NAMES[p.provider]??p.provider}</Badge> {p.code}{!p.recent&&' · за неделю продаж не было'}</small></div></div>;}
export function Prices({mode}:{mode:'prices'|'unit'}){const user=useSession(),path=usePathname();const [provider,setProvider]=useState('all'),[q,setQ]=useState('');
 const root=mode==='prices'?'/sales':'/finance';const canEdit=user.permissions.includes('catalog.write')||user.roles.includes('finance');
 const query=useQuery({queryKey:['sales-prices'],queryFn:()=>api<Overview>('/v2/sales/prices')});
 const tabs=routes.filter(i=>(i.href===root||i.href.startsWith(root+'/'))&&allowed(i,user.permissions)).map(i=>i.href===root?{...i,label:mode==='prices'?'Сводка':'Прибыль'}:i);
 const data=query.data;
 const rows=useMemo(()=>{const text=q.trim().toLowerCase();return (data?.items??[]).filter(p=>(provider==='all'||p.provider===provider)&&(!text||p.name.toLowerCase().includes(text)||p.code.includes(text)));},[data,provider,q]);
 const header=mode==='prices'?<EntityHeader title="Цены" description={data?`Фактические цены продаж за ${short(data.since)} — ${short(data.until)} и изменение к трём неделям до этого`:'Фактические цены продаж'} action={<Link className="fat-button fat-button-secondary" href="/sales/prices/promos">Акции WB</Link>}/>:<EntityHeader title="Юнит-экономика" description="Сколько остаётся с одной проданной единицы на каждой площадке"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const changed=data.items.filter(p=>p.price_change!==null&&Math.abs(p.price_change)>=5);
 const avg=(key:'marketplace_discount'|'payout_share',prov:string)=>{const list=data.items.filter(p=>p.provider===prov&&p[key]!==null);const w=list.reduce((s,p)=>s+p.units+p.units_before,0);return w?Math.round(list.reduce((s,p)=>s+(p[key] as number)*(p.units+p.units_before),0)*10/w)/10:null;};
 const expensive=data.items.filter(p=>p.price_index==='RED'||p.price_index==='YELLOW');
 const providers=[...new Set(data.items.map(p=>p.provider))].sort().reverse();
 return <>{header}<Tabs active={path} items={tabs}/>
 <div className="fat-kpis">
  {mode==='prices'?<article className="fat-kpi"><span>Цена изменилась на 5 % и больше</span><strong>{changed.length}</strong><small>из {data.items.length} товаров на площадках</small></article>:<article className="fat-kpi"><span>Без себестоимости</span><strong>{new Set(data.items.filter(p=>p.cost===null).map(p=>p.id)).size}</strong><small>товаров — прибыль на единицу не посчитана</small></article>}
  {mode==='prices'&&data.current_loaded&&<Link href="/sales/prices/index" className={'fat-kpi'+(expensive.length?' fat-kpi-alert':'')}><span>Ozon: цена выше, чем на других площадках</span><strong>{expensive.length}</strong><small>индекс «невыгодная» или «умеренная» — что сделать →</small></Link>}
  {providers.map(p=><article className="fat-kpi" key={p}><span>{NAMES[p]}: остаётся продавцу</span><strong>{pct(avg('payout_share',p))}</strong><small>от цены продавца{p==='wb'?' · без логистики WB':' · после комиссии и доставки'}</small></article>)}
  {mode==='prices'&&providers.map(p=><article className="fat-kpi" key={'d'+p}><span>{NAMES[p]}: скидка площадки</span><strong>{pct(avg('marketplace_discount',p))}</strong><small>покупатель платит меньше цены продавца</small></article>)}
 </div>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Товары · {rows.length}</h2><div className="fat-row"><input aria-label="Поиск товара" placeholder="Название или артикул" value={q} onChange={e=>setQ(e.target.value)}/><div className="fat-segmented" role="group" aria-label="Площадка">{[['all','Все'],...providers.map(p=>[p,NAMES[p]??p])].map(([k,l])=><button key={k} aria-pressed={provider===k} onClick={()=>setProvider(k)}>{l}</button>)}</div></div></div>
  {rows.length?<div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales fat-prices"><thead><tr><th>Товар</th><th className="fat-num">Продано за неделю</th><th className="fat-num">Цена продавца</th>{mode==='prices'?<><th className="fat-num">Изменение</th><th className="fat-num">Платит покупатель</th><th className="fat-num">Цена сейчас</th></>:null}<th className="fat-num">Получаем с 1 шт.</th>{mode==='unit'&&<><th className="fat-num">Себестоимость, ₽/шт.</th><th className="fat-num">Прибыль с 1 шт.</th><th className="fat-num">Маржа</th></>}</tr></thead>
  <tbody>{rows.map(p=><tr key={p.id+p.provider}><td><Cell p={p}/></td><td className="fat-num" data-label="За неделю">{number(p.units)}</td><td className="fat-num" data-label="Цена продавца"><strong>{money(p.seller_price)}</strong></td>
   {mode==='prices'&&<><td className="fat-num" data-label="Изменение">{p.price_change===null?<span className="fat-muted">—</span>:<span className={'fat-delta '+(Math.abs(p.price_change)<1?'':p.price_change>0?'fat-up':'fat-down')}>{p.price_change>0?'+':''}{number(p.price_change)} %</span>}{p.previous_price&&<small>было {money(p.previous_price)}</small>}</td><td className="fat-num" data-label="Платит покупатель">{money(p.buyer_price)}{p.marketplace_discount!==null&&<small>скидка площадки {pct(p.marketplace_discount)}</small>}</td><td className="fat-num" data-label="Цена сейчас">{p.current_price?<>{money(p.current_price)}<small><Link href={'/sales/prices/preview?sku='+encodeURIComponent(p.id)}>изменить →</Link></small>{p.seller_price&&Math.abs(Number(p.current_price)/Number(p.seller_price)-1)>0.15&&<small><Badge tone="warning">{Number(p.current_price)>Number(p.seller_price)?'выше':'ниже'} фактической на {number(Math.round(Math.abs(Number(p.current_price)/Number(p.seller_price)-1)*100))} %</Badge></small>}{p.promo_price&&p.promo_price!==p.current_price&&<small>с акциями {money(p.promo_price)}</small>}{p.price_index&&<small><Badge tone={INDEX_TONE[p.price_index]??'neutral'}>{p.price_index_label}</Badge></small>}{p.commission_percent!=null&&<small>комиссия {p.commission_percent} %</small>}{p.actions&&p.actions.length>0&&<small title={p.actions.join(', ')}>акций: {p.actions.length}</small>}</>:<span className="fat-muted">—</span>}</td></>}
   <td className="fat-num" data-label="Получаем с 1 шт.">{money(p.payout)}<small>{pct(p.payout_share)} от цены{!p.includes_logistics&&' · без логистики'}</small></td>
   {mode==='unit'&&<><td className="fat-num" data-label="Себестоимость">{canEdit&&p.version?<CostInput id={p.id} version={p.version} value={p.cost??null}/>:p.cost?money(p.cost):<span className="fat-muted">не указана</span>}</td><td className="fat-num" data-label="Прибыль с 1 шт.">{p.profit?<strong className={Number(p.profit)<0?'fat-negative':''}>{money(p.profit)}</strong>:<span className="fat-muted">—</span>}</td><td className="fat-num" data-label="Маржа">{p.margin!==null&&p.margin!==undefined?<Badge tone={p.margin<10?'error':p.margin<25?'warning':'success'}>{number(p.margin)} %</Badge>:''}</td></>}
  </tr>)}</tbody></table></div>:<EmptyState title="Нет продаж" description="За последние 4 недели продаж по фильтру нет."/>}
 </section>
 <p className="fat-muted fat-footnote">Средние по фактическим продажам. «Цена сейчас» — цена, установленная на площадке по API (Ozon: индекс цены относительно других продавцов и комиссия FBO). Ozon: «получаем» — после комиссии и доставки. WB: после комиссии, без логистики и хранения (нет доступа к финансовому отчёту). {mode==='unit'?<>Себестоимость указывается за единицу товара; для наборов умножается на число единиц в предложении.</>:<>Что изменит новая цена — <Link href="/sales/prices/preview">расчёт изменения цены</Link>.</>}</p>
 </>;}
