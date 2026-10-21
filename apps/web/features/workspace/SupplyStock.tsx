'use client';
import {ListCount} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useMemo,useState,type CSSProperties} from 'react';
import {Warehouse,Package,TriangleAlert,MapPin,Truck,ArrowUpRight} from 'lucide-react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,Button,ErrorState,EmptyState,CollapsiblePanel,ExpandableList} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {PROVIDER_COLORS} from '../sales/Sales';
import {SupplySummary,SupplySkeleton} from './SupplyTiles';
import {SearchInput} from '../../ui/SearchInput';
import styles from './Supply.module.css';
type Region={name:string;available:number;grade:string;grade_label:string};
type Item={id:string;code:string;name:string;photo_url:string|null;provider:string;available:number;daily:string;days:string|null;regions_with_stock:number;top_region:string|null;top_share:number|null;deficit_regions:string[];status:Status;stale:boolean;regions:Region[];daily_own:string;own_week:number};
type Status='out'|'own'|'one_region'|'deficit'|'ok'|'idle';
type Overview={sources:{provider:string;name:string;updated_at:string|null;error:boolean;rows:number}[];missing:string[];clusters:{provider:string;name:string;available:number;products:number;deficit:number}[];products:Item[];unknown_products:number};
const STATUS:Record<Status,[string,string]>={out:['Нет в наличии','error'],own:['Только со своего склада','warning'],one_region:['Почти всё в одном регионе','warning'],deficit:['Дефицит в регионах','warning'],ok:['В норме','success'],idle:['Нет остатка, продаж почти нет','neutral']};
const NAMES:Record<string,string>={wb:'WB',ozon:'Ozon'};
export function SupplyStock(){const user=useSession(),path=usePathname();const [filter,setFilter]=useState<Status|'all'>('all'),[q,setQ]=useState('');
 const query=useQuery({queryKey:['supply-stock'],queryFn:()=>api<Overview>('/v2/supply/stock')});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const data=query.data;
 const rows=useMemo(()=>{return (data?.products??[]).filter(p=>(filter==='all'||p.status===filter)&&textMatches(q,p.name,p.code));},[data,filter,q]);
 const header=<EntityHeader title="Остатки на складах площадок" description="Где лежит товар и в каких регионах его не хватает"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><SupplySkeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const count=(s:Status)=>data.products.filter(p=>p.status===s).length;
 const lost=data.products.filter(p=>p.status==='out').reduce((sum,p)=>sum+Number(p.daily),0);
 const total=data.clusters.reduce((sum,c)=>sum+c.available,0),max=Math.max(1,...data.clusters.map(c=>c.available));
 const available=data.products.reduce((sum,p)=>sum+p.available,0);
 const attention=data.products.filter(p=>['out','own','one_region','deficit'].includes(p.status)).length;
 const filters:[Status|'all',string][]=[['all','Все'],['out','Нет в наличии'],['own','Свой склад'],['one_region','Один регион'],['deficit','Дефицит'],['ok','В норме'],['idle','Почти нет продаж']];
 return <>{header}<Tabs active={path} items={tabs}/><div className={styles.workspace}>
  <SupplySummary eyebrow="ОБЗОР СКЛАДА" title="Держите остатки под контролем" description="Наличие и распределение товаров на WB и Ozon" metrics={[{label:'Доступно, шт.',value:available,icon:Warehouse},{label:'Позиций площадок',value:data.products.length,icon:Package},{label:'Требуют внимания',value:attention,icon:TriangleAlert}]}/>
  {data.missing.length>0&&<div className={styles.notice}><TriangleAlert size={19} aria-hidden="true"/><div>{data.missing.join(', ')}: остатки не загружаются — у ключа нет доступа к аналитике. По {data.unknown_products} товарам наличие на этой площадке неизвестно. {user.permissions.includes('integrations.read')&&<Link className="fat-link" href="/settings/integrations">Подключения</Link>}</div></div>}
  {data.clusters.length>0&&<CollapsiblePanel className={styles.regionPanel} title={`Где лежит товар · ${number(total)} шт.`} storageKey="foodautoteam:panel:stock-regions" count={data.clusters.length}><ExpandableList className={styles.regions} limit={6}>{data.clusters.map(c=><li className={styles.region} key={c.provider+c.name}><div className={styles.regionHeader}><strong>{c.name}</strong><Badge tone={c.provider}>{NAMES[c.provider]??c.provider}</Badge></div><strong>{number(c.available)}<span>шт.</span></strong><div className={styles.regionTrack}><i style={{width:Math.max(c.available?2:0,c.available*100/max)+'%',background:PROVIDER_COLORS[c.provider]}}/></div><small>{c.products?`${c.products} тов. с остатком`:'Нет остатка'}{c.deficit?` · дефицит по ${c.deficit}`:''}</small></li>)}</ExpandableList><p className="fat-muted fat-footnote">Регионы — кластеры складов Ozon. Дефицит — оценка самой площадки: товар заканчивался или закончился в регионе, где его покупают.</p></CollapsiblePanel>}
  <div className={styles.toolbar}><div><h2 id="stock-products-title">Товары на складах <span>{number(rows.length)}</span></h2><span className={styles.caption}>{lost>0?`≈ ${number(Math.round(lost))} шт. продаж в день под угрозой из-за отсутствия товара`:'Запас, скорость продаж и регионы доставки'}</span></div><SearchInput className={styles.search} label="Поиск товара" placeholder="Название или артикул" value={q} onValueChange={setQ}/></div>
  <div className={styles.filters} role="group" aria-label="Статус">{filters.map(([value,label])=><button className="fat-control" key={value} type="button" aria-pressed={filter===value} onClick={()=>setFilter(value)}>{label}<span>{number(value==='all'?data.products.length:count(value))}</span></button>)}</div>
  <ListCount shown={rows.length} total={data.products.length}/>
  {rows.length?<section className={styles.grid} aria-labelledby="stock-products-title">{rows.map((p,index)=>{
   const tone=p.status==='out'?'rose':p.status==='ok'?'mint':p.status==='idle'?'slate':'amber';
   return <article data-ui="record-card" key={p.id+p.provider} className={styles.tile} data-tone={tone} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}>
    <div className={styles.tileHead}>{p.photo_url?<Image className={styles.photo} src={p.photo_url} alt="" width={46} height={46} unoptimized/>:<span className={styles.icon}><Package size={23} strokeWidth={1.8} aria-hidden="true"/></span>}<Badge tone={p.provider}>{NAMES[p.provider]??p.provider}</Badge></div>
    <h3 className={styles.productName}><Link className="fat-link" href={'/products/'+p.id+'/stock'}>{p.name}</Link></h3><span className={styles.code}>{p.code}</span>
    <div className={styles.badges}><span className={styles.status}><i aria-hidden="true"/>{STATUS[p.status][0]}</span>{p.stale&&<Badge tone="warning">Данные устарели</Badge>}</div>
    <dl className={styles.metrics}><div><dt>Доступно, шт.</dt><dd>{number(p.available)}</dd></div><div><dt>Продаж в день</dt><dd>{number(p.daily)}</dd></div><div data-coverage={p.days===null?'unknown':Number(p.days)<14?'low':Number(p.days)<30?'medium':'high'}><dt>Хватит, дн.</dt><dd>{number(p.days)}</dd></div></dl>
    <div className={styles.location}><div><MapPin size={16} aria-hidden="true"/><div><span>Где лежит</span><strong>{p.top_region??'Нет на складах площадки'}</strong>{p.top_region&&p.top_share!==null&&p.regions_with_stock>1&&<span>{p.top_share} % остатка · всего регионов: {p.regions_with_stock}</span>}</div></div><div><TriangleAlert size={16} aria-hidden="true"/><div><span>Где не хватает</span><strong>{p.deficit_regions.length?p.deficit_regions.join(', '):'Дефицит по регионам не отмечен'}</strong></div></div>{p.status==='own'&&<div><Truck size={16} aria-hidden="true"/><div><span>Продажи со своего склада</span><strong>{number(p.own_week)} шт. за неделю</strong></div></div>}</div>
    <div className={styles.stockFooter}><Link href={'/products/'+p.id+'/stock'} className={`fat-button fat-button-secondary ${styles.tileLink}`} aria-label={`Открыть остатки: ${p.name} · ${NAMES[p.provider]??p.provider}`}>Открыть остатки<ArrowUpRight size={17} aria-hidden="true"/></Link>{p.provider==='ozon'&&user.permissions.includes('catalog.read')&&<Link href="/supply/ozon" className={`fat-button fat-button-secondary ${styles.tileLink}`} aria-label={`План поставок: ${p.name}`}>План поставок<Truck size={16} aria-hidden="true"/></Link>}</div>
   </article>;
  })}</section>:<EmptyState title="Нет товаров по фильтру" description="Попробуйте другое название или вернитесь ко всем товарам." action={<Button variant="secondary" onClick={()=>{setQ('');setFilter('all');}}>Сбросить поиск и фильтр</Button>}/>}
  <p className={styles.footnote}>Продаж в день — среднее по загруженным продажам площадки за 28 полных дней, включая продажи Ozon со своего склада (FBS). «Нет в наличии» — товара нет на складах площадки и со своего склада за неделю его не продавали. «Один регион» — почти весь остаток сосредоточен в одном регионе, покупатели в других регионах ждут дольше. Без остатка и почти без продаж: {number(count('idle'))}. Обновлено: {data.sources.filter(s=>s.rows).map(s=>`${s.name} ${timestamp(s.updated_at)}`).join(', ')||'нет данных'}. Сколько отправить в каждый регион — <Link className="fat-link" href="/supply/ozon">Распределение Ozon по регионам</Link>.</p>
 </div></>;
}
