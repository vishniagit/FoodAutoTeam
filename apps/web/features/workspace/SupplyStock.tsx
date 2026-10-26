'use client';
import {useMarketplaceLayout} from '../../ui/MarketplaceLayoutContext';

import {responseHelpContext} from '../../lib/contextHelp';
import {ListCount} from '../../ui/ListToolbar';
import {stockFilters,stockPage} from './stockView';
import compact from './StockList.module.css';
import {useRef,type CSSProperties} from 'react';
import {Warehouse,Package,TriangleAlert,MapPin,Truck,ArrowUpRight} from 'lucide-react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,Button,ErrorState,EmptyState,CollapsiblePanel,ExpandableList,Select} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {PROVIDER_COLORS} from '../sales/Sales';
import {SupplySummary,SupplySkeleton} from './SupplyTiles';
import {SearchInput} from '../../ui/SearchInput';
import styles from './Supply.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
type Region={name:string;available:number;grade:string;grade_label:string};
type Item={id:string;code:string;name:string;photo_url:string|null;provider:string;available:number;daily:string;days:string|null;regions_with_stock:number;top_region:string|null;top_share:number|null;deficit_regions:string[];status:Status;stale:boolean;regions:Region[];daily_own:string;own_week:number};
type Status='out'|'own'|'one_region'|'deficit'|'ok'|'idle';
type Overview={sources:{provider:string;name:string;updated_at:string|null;error:boolean;rows:number}[];missing:string[];clusters:{provider:string;name:string;available:number;products:number;deficit:number}[];products:Item[];unknown_products:number};
const STATUS:Record<Status,[string,string]>={out:['Нет в наличии','error'],own:['Только со своего склада','warning'],one_region:['Почти всё в одном регионе','warning'],deficit:['Дефицит в регионах','warning'],ok:['В норме','success'],idle:['Нет остатка, продаж почти нет','neutral']};
const NAMES:Record<string,string>={wb:'WB',ozon:'Ozon',ym:'Яндекс Маркет'};
export function SupplyStock(){const managed=useMarketplaceLayout();const user=useSession(),path=usePathname();const params=useSearchParams(),filters=stockFilters(params),{status:filter,q}=filters;const listTitle=useRef<HTMLHeadingElement>(null);
 const update=(values:Record<string,string>,resetPage=true)=>{const next=new URLSearchParams(params.toString());if(resetPage)next.delete('page');for(const [key,value] of Object.entries(values)){if(!value||value==='all'||(key==='page'&&value==='1'))next.delete(key);else next.set(key,value);}window.history.replaceState(null,'',path+(next.size?'?'+next.toString():''));};
 const turnPage=(page:number)=>{update({page:String(page)},false);listTitle.current?.focus();listTitle.current?.scrollIntoView({block:'start'});};
 const query=useQuery({queryKey:['supply-stock',filters.provider],queryFn:()=>api<Overview>('/v2/supply/stock?provider='+filters.provider)});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const data=query.data;
 const selection=stockPage(data?.products??[],filters);const rows=selection.filtered;
 const header=<EntityHeader title="Остатки на складах площадок" description="Где лежит товар и в каких регионах его не хватает"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><SupplySkeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const count=(s:Status)=>selection.searched.filter(p=>p.status===s).length;
 const lost=rows.filter(p=>p.status==='out').reduce((sum,p)=>sum+Number(p.daily),0);
 const regions=new Map<string,Overview['clusters'][number]>();for(const p of rows){for(const r of p.regions){const key=p.provider+':'+r.name;const c=regions.get(key)??{provider:p.provider,name:r.name,available:0,products:0,deficit:0};c.available+=r.available;if(r.available>0)c.products++;if(['DEFICIT','WAS_DEFICIT'].includes(r.grade))c.deficit++;regions.set(key,c);}}const clusters=Array.from(regions.values()).sort((a,b)=>b.available-a.available||a.name.localeCompare(b.name));
 const total=clusters.reduce((sum,c)=>sum+c.available,0),max=Math.max(1,...clusters.map(c=>c.available));
 const available=rows.reduce((sum,p)=>sum+p.available,0);
 const attention=rows.filter(p=>['out','own','one_region','deficit'].includes(p.status)).length;
 const statusOptions:[Status|'all',string][]=[['all','Все'],['out','Нет в наличии'],['own','Свой склад'],['one_region','Один регион'],['deficit','Дефицит'],['ok','В норме'],['idle','Почти нет продаж']];
 return <>{header}<Tabs active={path} items={tabs}/><div className={styles.workspace}>
  <SupplySummary eyebrow="ОБЗОР СКЛАДА" title="Держите остатки под контролем" description="Показатели по всему выбранному отбору, включая следующие страницы" metrics={[{label:'Доступно, шт.',help:{id:'workspace-supply-stock.360f9172'} as const,value:available,icon:Warehouse},{label:'Позиций площадок',help:{id:'workspace-supply-stock.58a0edde'} as const,value:rows.length,icon:Package},{label:'Требуют внимания',help:{id:'workspace-supply-stock.1a25c7b2'} as const,value:attention,icon:TriangleAlert}]}/>
  {data.missing.length>0&&<div className={styles.notice}><TriangleAlert size={19} aria-hidden="true"/><div>{data.missing.join(', ')}: остатки не загружаются — у ключа нет доступа к аналитике. По {data.unknown_products} товарам наличие на этой площадке неизвестно. {user.permissions.includes('integrations.read')&&<Link className="fat-link" href="/settings/integrations">Подключения</Link>}</div></div>}
  {clusters.length>0&&<CollapsiblePanel help={{id:'workspace-supply-stock.block'}} className={styles.regionPanel} title={`Где лежит товар · ${number(total)} шт.`} storageKey="foodautoteam:panel:stock-regions" count={clusters.length}><ExpandableList className={styles.regions} limit={6}>{clusters.map(c=><li className={styles.region} key={c.provider+c.name}><div className={styles.regionHeader}><strong>{c.name}</strong><Badge tone={c.provider}>{NAMES[c.provider]??c.provider}</Badge></div><strong>{number(c.available)}<span>шт.</span></strong><div className={styles.regionTrack}><i style={{width:Math.max(c.available?2:0,c.available*100/max)+'%',background:PROVIDER_COLORS[c.provider]}}/></div><small>{c.products?`${c.products} тов. с остатком`:'Нет остатка'}{c.deficit?` · дефицит по ${c.deficit}`:''}</small></li>)}</ExpandableList><p className="fat-muted fat-footnote">Регионы — кластеры складов Ozon. Дефицит — оценка самой площадки: товар заканчивался или закончился в регионе, где его покупают.</p></CollapsiblePanel>}
  <div className={styles.toolbar}><div><HelpHeading as="h2" help={{id:'workspace-supply-stock.136b9b2b'}} id="stock-products-title" tabIndex={-1} ref={listTitle}>Товары на складах <span>{number(rows.length)}</span></HelpHeading><span className={styles.caption}>{lost>0?`≈ ${number(Math.round(lost))} шт. продаж в день под угрозой из-за отсутствия товара`:'Запас, скорость продаж и регионы доставки'}</span></div><SearchInput className={styles.search} label="Поиск товара" placeholder="Название или артикул" value={q} onValueChange={value=>update({q:value})}/></div>
  {!managed&&<Select label="Площадка" value={filters.provider} onChange={event=>update({provider:event.target.value})}><option value="all">Все площадки</option><option value="wb">WB</option><option value="ozon">Ozon</option><option value="ym">Яндекс Маркет</option></Select>}
  <div className={styles.filters} role="group" aria-label="Статус">{statusOptions.map(([value,label])=><button className="fat-control" key={value} type="button" aria-pressed={filter===value} onClick={()=>update({status:value})}>{label}<span>{number(value==='all'?selection.searched.length:count(value))}</span></button>)}</div>
  <ListCount shown={selection.visible.length} total={rows.length}/>
  <p className="fat-muted">Страница {selection.page} из {selection.pages}. Сводка охватывает все {rows.length} позиций отбора.</p>
  {rows.length?<section className={compact.list} aria-labelledby="stock-products-title">{selection.visible.map((p,index)=>{
   const tone=p.status==='out'?'rose':p.status==='ok'?'mint':p.status==='idle'?'slate':'amber';
   return <article data-ui="record-card" key={p.id+p.provider} className={`${styles.tile} ${compact.card}`} data-tone={tone} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}>
    <div className={compact.identity}>{p.photo_url?<Image className={compact.photo} src={p.photo_url} alt="" width={36} height={36} unoptimized/>:<span className={compact.photo}><Package size={22} aria-hidden="true"/></span>}<div><h3 className={compact.name}><Link className="fat-link" href={'/products/'+p.id+'/stock'}>{p.name}</Link></h3><div className={compact.code}><span>{p.code}</span><Badge tone={p.provider}>{NAMES[p.provider]??p.provider}</Badge></div></div></div>
    <div className={styles.badges}><span className={styles.status}><i aria-hidden="true"/>{STATUS[p.status][0]}</span>{p.stale&&<Badge tone="warning">Данные устарели</Badge>}</div>
    <dl className={compact.metrics}><div><dt>Доступно, шт.<ContextHelp help={{id:'workspace-supply-stock.360f9172'}}/></dt><dd>{number(p.available)}</dd></div><div><dt>Продаж в день<ContextHelp help={{id:'workspace-supply-stock.51975c88'}}/></dt><dd>{number(p.daily)}</dd></div><div data-coverage={p.days===null?'unknown':Number(p.days)<14?'low':Number(p.days)<30?'medium':'high'}><dt>Хватит, дн.<ContextHelp help={{id:'workspace-supply-stock.74fdc5cd'}}/></dt><dd>{number(p.days)}</dd></div></dl>
    <details className={compact.details}><summary>Регионы и подробности</summary><div className={styles.location}><div><MapPin size={16} aria-hidden="true"/><div data-help-anchor><span>Где лежит<ContextHelp help={{id:'workspace-supply-stock.fact-2500ac41',context:{...responseHelpContext(data)}}}/></span><strong>{p.top_region??(p.provider==='ym'?'Склады и магазины FBS/FBY':'Нет на складах площадки')}</strong>{p.top_region&&p.top_share!==null&&p.regions_with_stock>1&&<span>{p.top_share} % остатка · всего регионов: {p.regions_with_stock}</span>}</div></div><div><TriangleAlert size={16} aria-hidden="true"/><div data-help-anchor><span>Где не хватает<ContextHelp help={{id:'workspace-supply-stock.fact-f4b4d43c',context:{...responseHelpContext(data)}}}/></span><strong>{p.deficit_regions.length?p.deficit_regions.join(', '):'Дефицит по регионам не отмечен'}</strong></div></div>{p.status==='own'&&<div><Truck size={16} aria-hidden="true"/><div data-help-anchor><span>Продажи со своего склада<ContextHelp help={{id:'workspace-supply-stock.fact-aa2dc295',context:{...responseHelpContext(data),value:p.own_week,unit:'number'}}}/></span><strong>{number(p.own_week)} шт. за неделю</strong></div></div>}</div>
    <div className={styles.stockFooter}><Link href={'/products/'+p.id+'/stock'} className={`fat-button fat-button-secondary ${styles.tileLink}`} aria-label={`Открыть остатки: ${p.name} · ${NAMES[p.provider]??p.provider}`}>Открыть остатки<ArrowUpRight size={17} aria-hidden="true"/></Link>{p.provider==='ozon'&&user.permissions.includes('catalog.read')&&<Link href="/supply/ozon" className={`fat-button fat-button-secondary ${styles.tileLink}`} aria-label={`План поставок: ${p.name}`}>План поставок<Truck size={16} aria-hidden="true"/></Link>}</div></details>
   </article>;
  })}</section>:<EmptyState title="Нет товаров по фильтру" description="Попробуйте другое название или вернитесь ко всем товарам." action={<Button variant="secondary" onClick={()=>update({q:'',status:'all',provider:'all'})}>Сбросить поиск и фильтр</Button>}/>}
  {selection.pages>1&&<nav className={compact.pagination} aria-label="Страницы остатков"><Button variant="secondary" disabled={selection.page===1} onClick={()=>turnPage(selection.page-1)}>Назад</Button><span>Страница {selection.page} из {selection.pages}</span><Button variant="secondary" disabled={selection.page===selection.pages} onClick={()=>turnPage(selection.page+1)}>Далее</Button></nav>}
  <p className={styles.footnote}>Продаж в день — среднее по загруженным продажам площадки за 28 полных дней, включая продажи Ozon со своего склада (FBS). «Нет в наличии» — товара нет на складах площадки и со своего склада за неделю его не продавали. «Один регион» — почти весь остаток сосредоточен в одном регионе, покупатели в других регионах ждут дольше. Без остатка и почти без продаж: {number(count('idle'))}. Обновлено: {data.sources.filter(s=>s.rows).map(s=>`${s.name} ${timestamp(s.updated_at)}`).join(', ')||'нет данных'}. Сколько отправить в каждый регион — <Link className="fat-link" href="/supply/ozon">Распределение Ozon по регионам</Link>.</p>
 </div></>;
}
