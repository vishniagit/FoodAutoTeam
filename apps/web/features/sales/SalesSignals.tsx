'use client';
import Link from 'next/link';
import Image from 'next/image';
import {TrendingDown,TrendingUp,Warehouse,Truck,MapPin} from 'lucide-react';
import {MetricTiles,type Metric} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {EntityHeader,Tabs,ErrorState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Head={id:string;name:string;code:string;photo_url:string|null};
type Change=Head&{before:string;after:number;percent:number|null;channels:{provider:string;before:string;after:number}[];task_id?:string|null;causes?:string[]};
type Stock=Head&{provider:string;available:number;daily:string;top_region:string|null;top_share:number|null;deficit_regions:string[];regions_with_stock:number;task_id:string|null};
type Overview={period:{since:string;until:string}|null;config:{drop_percent:number;min_units:number};drops:Change[];growth:Change[];stockouts:Stock[];own_stock:Stock[];one_region:Stock[];missing_stock:string[]};
const NAMES:Record<string,string>={wb:'WB',ozon:'Ozon',ym:'Яндекс Маркет'};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
const none=<span className="fat-muted">—</span>;
function Product({p,tab}:{p:Head&{provider?:string};tab:string}){return <div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+p.id+'/'+tab}>{p.name}</Link><small>{p.code}{p.provider&&' · '+(NAMES[p.provider]??p.provider)}</small></div></div>;}
function task(id?:string|null){return id?<Link className="fat-link" href={'/tasks/'+id}>Задача</Link>:none;}
/** Sales that moved: the product opens its sales, the task link only where the rule made one. */
function changeColumns(items:Change[],down:boolean):ColumnDef<Change>[]{return [
 {id:'name',header:'Товар',accessorFn:p=>p.name+' '+p.code,cell:({row:{original:p}})=><Product p={p} tab="sales"/>},
 {id:'before',header:'Обычно, шт./нед.',accessorFn:p=>Number(p.before),meta:{numeric:true,help:{id:'sales-sales-signals.e445ffd8'}},cell:({row:{original:p}})=>number(p.before)},
 {id:'after',header:'За неделю',accessorKey:'after',meta:{numeric:true,help:{id:'sales-sales-signals.71bc38fc'}},cell:({row:{original:p}})=>number(p.after)},
 {id:'percent',header:'Изменение',accessorFn:p=>p.percent??Infinity,meta:{numeric:true},cell:({row:{original:p}})=><span className={'fat-delta '+(down?'fat-down':'fat-up')}>{p.percent===null?'новые продажи':(p.percent>0?'▲ ':'▼ ')+Math.abs(p.percent)+' %'}</span>},
 {id:'channels',header:'По площадкам',enableSorting:false,cell:({row:{original:p}})=><small>{p.channels.map(c=>`${NAMES[c.provider]??c.provider} ${number(c.before)} → ${number(c.after)}`).join(' · ')}</small>},
 ...(down?[{id:'causes',header:'Возможные причины',enableSorting:false,cell:({row:{original:p}}:{row:{original:Change}})=>p.causes?.length?<small>{p.causes.join('; ')}</small>:<small className="fat-muted">в данных нет — проверьте рекламу и позиции в поиске</small>} satisfies ColumnDef<Change>]:[]),
 ...(down&&items.some(p=>p.task_id)?[{id:'task',header:'Задача',enableSorting:false,cell:({row:{original:p}}:{row:{original:Change}})=>task(p.task_id)} satisfies ColumnDef<Change>]:[]),
];}
/** Stock signals: the product opens its stock; empty regions and tasks hide their columns. */
function stockColumns(items:Stock[],kind:'out'|'own'|'region'):ColumnDef<Stock>[]{return [
 {id:'name',header:'Товар',accessorFn:p=>p.name+' '+p.code,cell:({row:{original:p}})=><Product p={p} tab="stock"/>},
 {id:'available',header:'Доступно, шт.',accessorKey:'available',meta:{numeric:true,help:{id:'sales-sales-signals.360f9172'}},cell:({row:{original:p}})=>number(p.available)},
 {id:'daily',header:'Продаж в день',accessorFn:p=>Number(p.daily),meta:{numeric:true,help:{id:'sales-sales-signals.51975c88'}},cell:({row:{original:p}})=>number(p.daily)},
 ...(kind==='region'?[{id:'top',header:'Где лежит',enableSorting:false,meta:{help:{id:'sales-sales-signals.fact-2500ac41'}},cell:({row:{original:p}}:{row:{original:Stock}})=>p.top_region?<>{p.top_region}{p.top_share!==null&&<small> · {p.top_share} % остатка</small>}</>:none} satisfies ColumnDef<Stock>]:[]),
 ...(items.some(p=>p.deficit_regions.length)?[{id:'deficit',header:kind==='region'?'Где не хватает':'Где был дефицит',enableSorting:false,cell:({row:{original:p}}:{row:{original:Stock}})=>p.deficit_regions.length?<small>{p.deficit_regions.join(', ')}</small>:none} satisfies ColumnDef<Stock>]:[]),
 ...(kind==='out'&&items.some(p=>p.task_id)?[{id:'task',header:'Задача',enableSorting:false,cell:({row:{original:p}}:{row:{original:Stock}})=>task(p.task_id)} satisfies ColumnDef<Stock>]:[]),
];}
function Changes({items,down}:{items:Change[];down:boolean}){return <DataTable data={items} columns={changeColumns(items,down)} label={down?'Продажи упали':'Продажи растут'} stickyColumn="name" cards="sales" rowId={p=>p.id}/>;}
function Stocks({items,kind,label}:{items:Stock[];kind:'out'|'own'|'region';label:string}){return <DataTable data={items} columns={stockColumns(items,kind)} label={label} stickyColumn="name" cards="sales" rowId={p=>p.id+p.provider}/>;}
export function SalesSignals(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['sales-signals'],queryFn:()=>api<Overview>('/v2/sales/signals')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const data=query.data;
 const header=<EntityHeader title="Сигналы продаж" description={data?.period?`Неделя ${short(data.period.since)} — ${short(data.period.until)} против средней недели за 3 предыдущие`:'Что изменилось в продажах и наличии'}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const lost=data.stockouts.reduce((s,p)=>s+Number(p.daily),0);
 const blocks:Metric[]=[{href:'#stockouts',label:'Нет в наличии',help:{id:'sales-sales-signals.44fb78a7'} as const,value:data.stockouts.length,icon:Warehouse,tone:'rose',note:`≈ ${number(Math.round(lost))} шт. продаж в день`},{href:'#drops',label:'Продажи упали',help:{id:'sales-sales-signals.6fe6b7c4'} as const,value:data.drops.length,icon:TrendingDown,tone:'amber',note:`на ${data.config.drop_percent} % и больше`},{href:'#own_stock',label:'Только со своего склада',help:{id:'sales-sales-signals.248c0487'} as const,value:data.own_stock.length,icon:Truck,tone:'blue',note:'Нет на складах Ozon'},{href:'#one_region',label:'Остаток в одном регионе',help:{id:'sales-sales-signals.68fc95f2'} as const,value:data.one_region.length,icon:MapPin,tone:'violet',note:'Доставка в другие регионы дольше'},{href:'#growth',label:'Продажи растут',help:{id:'sales-sales-signals.5a71ce72'} as const,value:data.growth.length,icon:TrendingUp,tone:'mint',note:'Проверьте запас'}];
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 <MetricTiles label="Сигналы по категориям" items={blocks} help={{id:'sales-sales-signals.block',context:responseHelpContext(data)}}/>
 {data.missing_stock.length>0&&<p className="fat-muted">Остатки {data.missing_stock.join(', ')} не загружаются: «нет в наличии» и регионы — только по остальным площадкам, а падения там могут быть из-за нехватки товара.</p>}
 <section className="fat-panel fat-flush" id="stockouts" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-sales-signals.43aa8738'}}>Нет в наличии — продажи теряются · {data.stockouts.length}</HelpHeading><Link className="fat-link" href="/supply">Что заказать →</Link></div>
  {data.stockouts.length?<Stocks items={data.stockouts} kind="out" label="Нет в наличии"/>:<p className="fat-pad fat-muted">Все продающиеся товары в наличии.</p>}
 </section>
 <section className="fat-panel fat-flush" id="drops" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-sales-signals.6fe6b7c4'}}>Продажи упали · {data.drops.length}</HelpHeading><small className="fat-muted">от {data.config.min_units} шт. в обычную неделю · <Link className="fat-link" href="/settings/automation">порог</Link></small></div>
  {data.drops.length?<Changes items={data.drops} down/>:<p className="fat-pad fat-muted">Заметных падений нет.</p>}</section>
 <section className="fat-panel fat-flush" id="own_stock" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-sales-signals.319cd280'}}>Нет на складах Ozon — продаются со своего склада · {data.own_stock.length}</HelpHeading><Link className="fat-link" href="/supply/ozon">План поставок на Ozon →</Link></div>
  {data.own_stock.length?<><Stocks items={data.own_stock} kind="own" label="Только со своего склада"/><p className="fat-pad fat-muted">Доставка со своего склада дольше, и Ozon хуже показывает такие товары. Задача не создаётся — товар есть в плане поставок.</p></>:<p className="fat-pad fat-muted">Нет товаров, которые продаются только со своего склада.</p>}</section>
 <section className="fat-panel fat-flush" id="one_region" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-sales-signals.60c1b4b8'}}>Почти весь остаток в одном регионе · {data.one_region.length}</HelpHeading><Link className="fat-link" href="/supply/stock">Остатки по регионам →</Link></div>
  {data.one_region.length?<Stocks items={data.one_region} kind="region" label="Остаток в одном регионе"/>:<p className="fat-pad fat-muted">Остатки распределены по регионам.</p>}</section>
 <section className="fat-panel fat-flush" id="growth" data-help-anchor><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-sales-signals.5a71ce72'}}>Продажи растут · {data.growth.length}</HelpHeading></div>{data.growth.length?<Changes items={data.growth} down={false}/>:<p className="fat-pad fat-muted">Заметного роста нет.</p>}</section>
 </div>;}
