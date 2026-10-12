'use client';
import Link from 'next/link';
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
function Product({p,tab}:{p:Head;tab:string}){return <div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link href={'/products/'+p.id+'/'+tab}>{p.name}</Link><small>{p.code}</small></div></div>;}
function TaskLink({id}:{id?:string|null}){return id?<Link href={'/tasks/'+id}>Задача →</Link>:<span className="fat-muted">—</span>;}
function Changes({items,tone}:{items:Change[];tone:'down'|'up'}){return <div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th className="fat-num">Обычно, шт./нед.</th><th className="fat-num">За неделю</th><th className="fat-num">Изменение</th><th>По площадкам</th>{tone==='down'&&<><th>Возможные причины</th><th>Задача</th></>}</tr></thead>
 <tbody>{items.map(p=><tr key={p.id}><td><Product p={p} tab="sales"/></td><td className="fat-num" data-label="Обычно">{number(p.before)}</td><td className="fat-num" data-label="За неделю"><strong>{number(p.after)}</strong></td><td className="fat-num" data-label="Изменение"><span className={'fat-delta '+(tone==='down'?'fat-down':'fat-up')}>{p.percent===null?'новые продажи':(p.percent>0?'▲ ':'▼ ')+Math.abs(p.percent)+' %'}</span></td><td data-label="По площадкам">{p.channels.map(c=><small key={c.provider}>{NAMES[c.provider]??c.provider}: {number(c.before)} → {number(c.after)}</small>)}</td>{tone==='down'&&<><td data-label="Возможные причины">{p.causes?.length?<ul className="fat-causes">{p.causes.map(c=><li key={c}>{c}</li>)}</ul>:<span className="fat-muted">в данных нет — проверьте рекламу и позиции в поиске</span>}</td><td data-label="Задача"><TaskLink id={p.task_id}/></td></>}</tr>)}</tbody></table></div>;}
export function SalesSignals(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['sales-signals'],queryFn:()=>api<Overview>('/v2/sales/signals')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const data=query.data;
 const header=<EntityHeader title="Сигналы продаж" description={data?.period?`Неделя ${short(data.period.since)} — ${short(data.period.until)} против средней недели за 3 предыдущие`:'Что изменилось в продажах и наличии'}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const lost=data.stockouts.reduce((s,p)=>s+Number(p.daily),0);
 const blocks:[string,string,number,string][]=[['stockouts','Нет в наличии',data.stockouts.length,`≈ ${number(Math.round(lost))} шт. продаж в день`],['drops','Продажи упали',data.drops.length,`на ${data.config.drop_percent} % и больше`],['own_stock','Только со своего склада',data.own_stock.length,'нет на складах Ozon'],['one_region','Остаток в одном регионе',data.one_region.length,'доставка в другие регионы дольше'],['growth','Продажи растут',data.growth.length,'проверьте запас']];
 return <>{header}<Tabs active={path} items={tabs}/>
 <div className="fat-kpis">{blocks.map(([id,label,count,note],i)=><a key={id} href={'#'+id} className={'fat-kpi'+(i===0&&count?' fat-kpi-alert':'')}><span>{label}</span><strong>{count}</strong><small>{note}</small></a>)}</div>
 {data.missing_stock.length>0&&<p className="fat-notice">Остатки {data.missing_stock.join(', ')} не загружаются, поэтому «нет в наличии» и регионы показаны только по остальным площадкам. Падения продаж на этих площадках могут быть вызваны нехваткой товара.</p>}
 <section className="fat-panel fat-flush" id="stockouts"><div className="fat-panel-head"><h2>Нет в наличии — продажи теряются</h2><Link href="/supply">Что заказать →</Link></div>
  {data.stockouts.length?<div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th>Площадка</th><th className="fat-num">Продавалось в день</th><th>Где был дефицит</th><th>Задача</th></tr></thead><tbody>{data.stockouts.map(p=><tr key={p.id+p.provider}><td><Product p={p} tab="stock"/></td><td data-label="Площадка"><Badge tone={p.provider}>{NAMES[p.provider]??p.provider}</Badge></td><td className="fat-num" data-label="В день"><strong>{number(p.daily)}</strong></td><td data-label="Где был дефицит">{p.deficit_regions.slice(0,3).join(', ')||<span className="fat-muted">—</span>}{p.deficit_regions.length>3&&<small>и ещё {p.deficit_regions.length-3}</small>}</td><td data-label="Задача"><TaskLink id={p.task_id}/></td></tr>)}</tbody></table></div>:<p className="fat-pad fat-muted">Все продающиеся товары в наличии.</p>}
 </section>
 {data.own_stock.length>0&&<section className="fat-panel fat-flush" id="own_stock"><div className="fat-panel-head"><h2>Нет на складах Ozon — продаются со своего склада</h2><Link href="/supply/ozon">План поставок на Ozon →</Link></div>
  <div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th className="fat-num">Продаж в день</th><th>Где был дефицит</th></tr></thead><tbody>{data.own_stock.map(p=><tr key={p.id+p.provider}><td><Product p={p} tab="stock"/></td><td className="fat-num" data-label="В день">{number(p.daily)}</td><td data-label="Где был дефицит">{p.deficit_regions.slice(0,3).join(', ')||<span className="fat-muted">—</span>}{p.deficit_regions.length>3&&<small>и ещё {p.deficit_regions.length-3}</small>}</td></tr>)}</tbody></table></div>
  <p className="fat-pad fat-muted">Продажи идут, но доставка со своего склада дольше, и Ozon хуже показывает такие товары. Задача не создаётся — товар есть в плане поставок.</p></section>}
 <section className="fat-panel fat-flush" id="drops"><div className="fat-panel-head"><h2>Продажи упали</h2><small className="fat-muted">не меньше {data.config.min_units} шт. в обычную неделю · порог в <Link href="/settings/automation">автоматизации</Link></small></div>
  {data.drops.length?<Changes items={data.drops} tone="down"/>:<p className="fat-pad fat-muted">Заметных падений нет.</p>}</section>
 <section className="fat-panel fat-flush" id="one_region"><div className="fat-panel-head"><h2>Почти весь остаток в одном регионе</h2><Link href="/supply/stock">Остатки по регионам →</Link></div>
  {data.one_region.length?<div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th className="fat-num">Доступно</th><th>Где лежит</th><th>Где не хватает</th></tr></thead><tbody>{data.one_region.map(p=><tr key={p.id+p.provider}><td><Product p={p} tab="stock"/></td><td className="fat-num" data-label="Доступно">{number(p.available)} <Badge tone={p.provider}>{NAMES[p.provider]}</Badge></td><td data-label="Где лежит">{p.top_region}{p.top_share!==null&&<small>{p.top_share} % остатка</small>}</td><td data-label="Где не хватает">{p.deficit_regions.slice(0,3).join(', ')||<span className="fat-muted">—</span>}</td></tr>)}</tbody></table></div>:<p className="fat-pad fat-muted">Остатки распределены по регионам.</p>}</section>
 <section className="fat-panel fat-flush" id="growth"><div className="fat-panel-head"><h2>Продажи растут</h2></div>{data.growth.length?<Changes items={data.growth} tone="up"/>:<p className="fat-pad fat-muted">Заметного роста нет.</p>}</section>
 </>;}
