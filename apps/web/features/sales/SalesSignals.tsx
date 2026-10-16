'use client';
import Link from 'next/link';
import type {CSSProperties} from 'react';
import {Package,TrendingDown,TrendingUp,Warehouse,Truck,MapPin,ArrowUpRight} from 'lucide-react';
import {MetricTiles,type Metric} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
type Head={id:string;name:string;code:string;photo_url:string|null};
type Change=Head&{before:string;after:number;percent:number|null;channels:{provider:string;before:string;after:number}[];task_id?:string|null;causes?:string[]};
type Stock=Head&{provider:string;available:number;daily:string;top_region:string|null;top_share:number|null;deficit_regions:string[];regions_with_stock:number;task_id:string|null};
type Overview={period:{since:string;until:string}|null;config:{drop_percent:number;min_units:number};drops:Change[];growth:Change[];stockouts:Stock[];own_stock:Stock[];one_region:Stock[];missing_stock:string[]};
const NAMES:Record<string,string>={wb:'WB',ozon:'Ozon'};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
function Product({p,tab}:{p:Head&{provider?:string};tab:string}){return <><div className={styles.cardHead}>{p.photo_url?<Image className={styles.photo} src={p.photo_url} alt="" width={60} height={60} unoptimized/>:<span className={styles.icon}><Package size={23} aria-hidden="true"/></span>}{p.provider&&<Badge tone={p.provider}>{NAMES[p.provider]??p.provider}</Badge>}</div><Link className={`fat-entity-link ${styles.productLink}`} href={'/products/'+p.id+'/'+tab}>{p.name}<small>{p.code}</small></Link></>;}
function TaskLink({id}:{id?:string|null}){return id?<Link className="fat-button fat-button-secondary" href={'/tasks/'+id}>Открыть задачу <ArrowUpRight size={16} aria-hidden="true"/></Link>:<small>Нет ссылки на задачу</small>;}
function Changes({items,tone}:{items:Change[];tone:'down'|'up'}){return <div className={`${styles.statusGrid} ${styles.compactGrid}`}>{items.map((p,index)=><article data-ui="record-card" key={p.id} className={`${styles.card} ${styles.numericCard}`} data-tone={tone==='down'?'rose':'mint'} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}><Product p={p} tab="sales"/><dl className={styles.cardNumbers}><div><dt>Обычно, шт./нед.</dt><dd>{number(p.before)}</dd></div><div><dt>За неделю</dt><dd>{number(p.after)}</dd></div></dl><div className={styles.meta}><span className={'fat-delta '+(tone==='down'?'fat-down':'fat-up')}>{p.percent===null?'новые продажи':(p.percent>0?'▲ ':'▼ ')+Math.abs(p.percent)+' %'}</span></div><div className={styles.facts}>{p.channels.map(c=><div key={c.provider}><span>{NAMES[c.provider]??c.provider}</span><strong>{number(c.before)} → {number(c.after)}</strong></div>)}</div>{tone==='down'&&<><details className={styles.disclosure} open><summary>Возможные причины</summary>{p.causes?.length?<ul className="fat-causes">{p.causes.map(c=><li key={c}>{c}</li>)}</ul>:<p>В данных нет — проверьте рекламу и позиции в поиске.</p>}</details><div className={styles.cardFooter}><TaskLink id={p.task_id}/></div></>}</article>)}</div>;}
function StockCards({items,kind}:{items:Stock[];kind:'out'|'own'|'region'}){return <div className={`${styles.statusGrid} ${styles.compactGrid}`}>{items.map((p,index)=><article data-ui="record-card" key={p.id+p.provider} className={`${styles.card} ${styles.numericCard}`} data-tone={kind==='out'?'rose':'amber'} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}><Product p={p} tab="stock"/><dl className={styles.cardNumbers}><div><dt>Доступно, шт.</dt><dd>{number(p.available)}</dd></div><div><dt>Продаж в день</dt><dd>{number(p.daily)}</dd></div></dl><div className={styles.facts}>{kind==='region'&&<div><span>Где лежит</span><strong>{p.top_region??'—'}{p.top_share!==null&&<small> · {p.top_share} % остатка</small>}</strong></div>}<div><span>{kind==='region'?'Где не хватает':'Где был дефицит'}</span><strong>{p.deficit_regions.join(', ')||'—'}</strong></div></div><div className={styles.cardFooter}><Link className="fat-button fat-button-secondary" href={'/products/'+p.id+'/stock'}>Посмотреть остатки <ArrowUpRight size={16} aria-hidden="true"/></Link>{kind==='out'&&<TaskLink id={p.task_id}/>}</div></article>)}</div>;}
export function SalesSignals(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['sales-signals'],queryFn:()=>api<Overview>('/v2/sales/signals')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const data=query.data;
 const header=<EntityHeader title="Сигналы продаж" description={data?.period?`Неделя ${short(data.period.since)} — ${short(data.period.until)} против средней недели за 3 предыдущие`:'Что изменилось в продажах и наличии'}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const lost=data.stockouts.reduce((s,p)=>s+Number(p.daily),0);
 const blocks:Metric[]=[{href:'#stockouts',label:'Нет в наличии',value:data.stockouts.length,icon:Warehouse,tone:'rose',note:`≈ ${number(Math.round(lost))} шт. продаж в день`},{href:'#drops',label:'Продажи упали',value:data.drops.length,icon:TrendingDown,tone:'amber',note:`на ${data.config.drop_percent} % и больше`},{href:'#own_stock',label:'Только со своего склада',value:data.own_stock.length,icon:Truck,tone:'blue',note:'Нет на складах Ozon'},{href:'#one_region',label:'Остаток в одном регионе',value:data.one_region.length,icon:MapPin,tone:'violet',note:'Доставка в другие регионы дольше'},{href:'#growth',label:'Продажи растут',value:data.growth.length,icon:TrendingUp,tone:'mint',note:'Проверьте запас'}];
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 <MetricTiles label="Сигналы по категориям" items={blocks}/>
 {data.missing_stock.length>0&&<p className="fat-notice">Остатки {data.missing_stock.join(', ')} не загружаются, поэтому «нет в наличии» и регионы показаны только по остальным площадкам. Падения продаж на этих площадках могут быть вызваны нехваткой товара.</p>}
 <section className="fat-panel fat-flush" id="stockouts"><div className="fat-panel-head"><h2>Нет в наличии — продажи теряются</h2><Link className="fat-button fat-button-secondary" href="/supply">Что заказать →</Link></div>
  {data.stockouts.length?<StockCards items={data.stockouts} kind="out"/>:<p className="fat-pad fat-muted">Все продающиеся товары в наличии.</p>}
 </section>
 <section className="fat-panel fat-flush" id="own_stock"><div className="fat-panel-head"><h2>Нет на складах Ozon — продаются со своего склада</h2><Link className="fat-button fat-button-secondary" href="/supply/ozon">План поставок на Ozon →</Link></div>{data.own_stock.length?<><StockCards items={data.own_stock} kind="own"/><p className="fat-pad fat-muted">Продажи идут, но доставка со своего склада дольше, и Ozon хуже показывает такие товары. Задача не создаётся — товар есть в плане поставок.</p></>:<p className="fat-pad fat-muted">Нет товаров, которые продаются только со своего склада.</p>}</section>
 <section className="fat-panel fat-flush" id="drops"><div className="fat-panel-head"><h2>Продажи упали</h2><small className="fat-muted">не меньше {data.config.min_units} шт. в обычную неделю · порог в <Link className="fat-link" href="/settings/automation">автоматизации</Link></small></div>
  {data.drops.length?<Changes items={data.drops} tone="down"/>:<p className="fat-pad fat-muted">Заметных падений нет.</p>}</section>
 <section className="fat-panel fat-flush" id="one_region"><div className="fat-panel-head"><h2>Почти весь остаток в одном регионе</h2><Link className="fat-button fat-button-secondary" href="/supply/stock">Остатки по регионам →</Link></div>
  {data.one_region.length?<StockCards items={data.one_region} kind="region"/>:<p className="fat-pad fat-muted">Остатки распределены по регионам.</p>}</section>
 <section className="fat-panel fat-flush" id="growth"><div className="fat-panel-head"><h2>Продажи растут</h2></div>{data.growth.length?<Changes items={data.growth} tone="up"/>:<p className="fat-pad fat-muted">Заметного роста нет.</p>}</section>
 </div>;}
