'use client';
import {useMemo,useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {PROVIDER_COLORS} from '../sales/Sales';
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
 const rows=useMemo(()=>{const text=q.trim().toLowerCase();return (data?.products??[]).filter(p=>(filter==='all'||p.status===filter)&&(!text||p.name.toLowerCase().includes(text)||p.code.includes(text)));},[data,filter,q]);
 const header=<EntityHeader title="Остатки на складах площадок" description="Где лежит товар и в каких регионах его не хватает"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const count=(s:Status)=>data.products.filter(p=>p.status===s).length;const lost=data.products.filter(p=>p.status==='out').reduce((s,p)=>s+Number(p.daily),0);
 const total=data.clusters.reduce((s,c)=>s+c.available,0),max=Math.max(1,...data.clusters.map(c=>c.available));
 return <>{header}<Tabs active={path} items={tabs}/>
 {data.missing.length>0&&<p className="fat-notice">{data.missing.join(', ')}: остатки не загружаются — у ключа нет доступа к аналитике. По {data.unknown_products} товарам наличие на этой площадке неизвестно. <Link href="/settings/integrations">Подключения</Link></p>}
 <div className="fat-kpis">
  <article className="fat-kpi fat-kpi-alert"><span>Нет в наличии, но продаются</span><strong>{count('out')}</strong><small>≈ {number(Math.round(lost))} шт. продаж в день под угрозой</small></article>
  <article className="fat-kpi"><span>Нет на складах Ozon, продаются со своего склада</span><strong>{count('own')}</strong><small><Link href="/supply/ozon">план поставок на Ozon →</Link></small></article>
  <article className="fat-kpi"><span>Почти весь остаток в одном регионе</span><strong>{count('one_region')}</strong><small>покупатели в других регионах ждут дольше</small></article>
  <article className="fat-kpi"><span>Дефицит в части регионов</span><strong>{count('deficit')}</strong></article>
  <article className="fat-kpi"><span>В норме</span><strong>{count('ok')}</strong><small>{count('idle')} без остатка, продаж почти нет</small></article>
 </div>
 {data.clusters.length>0&&<section className="fat-panel"><h2>Где лежит товар · {number(total)} шт.</h2><ul className="fat-warehouses fat-regions">{data.clusters.map(c=><li key={c.provider+c.name}><span>{c.name}<small>{c.products?`${c.products} тов. с остатком`:'нет остатка'}{c.deficit?` · дефицит по ${c.deficit}`:''}</small></span><i style={{width:Math.max(c.available?2:0,c.available*100/max)+'%',background:PROVIDER_COLORS[c.provider]}}/><strong>{number(c.available)}</strong></li>)}</ul><p className="fat-muted fat-footnote">Регионы — кластеры складов Ozon. Дефицит — оценка самой площадки: товар заканчивался или закончился в регионе, где его покупают.</p></section>}
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Товары · {rows.length}</h2><div className="fat-row"><input aria-label="Поиск товара" placeholder="Название или артикул" value={q} onChange={e=>setQ(e.target.value)}/><div className="fat-segmented" role="group" aria-label="Статус">{([['all','Все'],['out','Нет в наличии'],['own','Свой склад'],['one_region','Один регион'],['deficit','Дефицит'],['ok','В норме']] as [Status|'all',string][]).map(([k,l])=><button key={k} aria-pressed={filter===k} onClick={()=>setFilter(k)}>{l}</button>)}</div></div></div>
  {rows.length?<div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales fat-stock"><thead><tr><th>Товар</th><th className="fat-num">Доступно, шт.</th><th className="fat-num">Продаж в день</th><th className="fat-num">Хватит, дн.</th><th>Где лежит</th><th>Где не хватает</th></tr></thead>
  <tbody>{rows.map(p=><tr key={p.id+p.provider}><td><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link href={'/products/'+p.id+'/stock'}>{p.name}</Link><small><Badge tone={p.provider}>{NAMES[p.provider]??p.provider}</Badge> <Badge tone={STATUS[p.status][1]}>{STATUS[p.status][0]}</Badge>{p.status==='own'&&<> · со своего склада {number(p.own_week)} шт. за неделю</>}{p.stale&&<> · данные устарели</>}</small></div></div></td>
   <td className="fat-num" data-label="Доступно"><strong>{number(p.available)}</strong></td><td className="fat-num" data-label="Продаж в день">{number(p.daily)}</td><td className="fat-num" data-label="Хватит, дн.">{p.days===null?'—':<Badge tone={Number(p.days)<14?'error':Number(p.days)<30?'warning':'success'}>{number(p.days)}</Badge>}</td>
   <td data-label="Где лежит">{p.top_region?<>{p.top_region}{p.top_share!==null&&p.regions_with_stock>1&&<small>{p.top_share} % остатка · всего регионов: {p.regions_with_stock}</small>}</>:<span className="fat-muted">нигде</span>}</td>
   <td data-label="Где не хватает">{p.deficit_regions.length?<>{p.deficit_regions.slice(0,3).join(', ')}{p.deficit_regions.length>3&&<small>и ещё {p.deficit_regions.length-3}</small>}</>:<span className="fat-muted">—</span>}</td></tr>)}</tbody></table></div>
  :<EmptyState title="Нет товаров" description="По выбранному фильтру ничего не найдено."/>}
 </section>
 <p className="fat-muted fat-footnote">Продаж в день — среднее по загруженным продажам площадки за 28 полных дней, включая продажи Ozon со своего склада (FBS). «Нет в наличии» — товара нет на складах площадки и со своего склада за неделю его не продавали. Обновлено: {data.sources.filter(s=>s.rows).map(s=>`${s.name} ${timestamp(s.updated_at)}`).join(', ')||'нет данных'}. Сколько отправить в каждый регион — <Link href="/supply/ozon">Поставки на Ozon</Link>.</p>
 </>;}
