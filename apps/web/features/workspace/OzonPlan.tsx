'use client';
import {useMemo,useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {Download} from 'lucide-react';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Button,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
import {PROVIDER_COLORS} from '../sales/Sales';
type Line={cluster:string;share:number;daily:string;available:number;incoming:number;deficit:boolean;days:string|null;ship:number};
type Item={id:string;external_sku:string;article:string;name:string;offer_name:string;code:string;photo_url:string|null;unit_factor:number;daily:string;own_share:number;available:number;incoming:number;estimated:boolean;ship:number;clusters:Line[]};
type Plan={days:number;minimum:number;choices:number[];until:string;updated_at:string|null;clusters:{name:string;units:number;products:number}[];items:Item[];connected:boolean};
const csv=(rows:string[][])=>'﻿'+rows.map(r=>r.map(v=>/[;"\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v).join(';')).join('\n');
function save(name:string,rows:string[][]){const url=URL.createObjectURL(new Blob([csv(rows)],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();URL.revokeObjectURL(url);}
export function OzonPlan(){const user=useSession(),path=usePathname();const [days,setDays]=useState(28),[cluster,setCluster]=useState('all'),[all,setAll]=useState(false);
 const query=useQuery({queryKey:['ozon-plan',days],queryFn:()=>api<Plan>('/v2/supply/ozon-plan?days='+days)});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const data=query.data;
 const rows=useMemo(()=>(data?.items??[]).map(i=>({...i,lines:i.clusters.filter(l=>cluster==='all'||l.cluster===cluster)})).filter(i=>all||i.lines.some(l=>l.ship>0)),[data,cluster,all]);
 const header=<EntityHeader title="Поставки на склады Ozon" description="Сколько отправить в каждый регион, чтобы товара хватило на выбранный срок"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 if(!data.connected)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Ozon не подключён" description="План строится по остаткам и продажам Ozon." href="/settings/integrations" label="Подключения"/></>;
 const total=data.clusters.reduce((s,c)=>s+c.units,0);const selected=cluster==='all'?total:data.clusters.find(c=>c.name===cluster)?.units??0;
 const exportRows=()=>save(`ozon-${cluster==='all'?'все-регионы':cluster}-${data.until}.csv`,[['Регион','Артикул','SKU Ozon','Товар','Отправить, шт.','Продаж в день','Есть в регионе','В пути и в заявках'],...rows.flatMap(i=>i.lines.filter(l=>l.ship>0).map(l=>[l.cluster,i.article,i.external_sku,i.offer_name||i.name,String(l.ship),l.daily.replace('.',','),String(l.available),String(l.incoming)]))]);
 return <>{header}<Tabs active={path} items={tabs}/>
 <div className="fat-kpis">
  <article className="fat-kpi fat-kpi-alert"><span>Отправить всего</span><strong>{number(total)} шт.</strong><small>чтобы хватило на {data.days} дн.</small></article>
  <article className="fat-kpi"><span>Товаров в плане</span><strong>{data.items.filter(i=>i.ship>0).length}</strong><small>из {data.items.length} продающихся на Ozon</small></article>
  <article className="fat-kpi"><span>Регионов</span><strong>{data.clusters.length}</strong><small>{data.clusters.slice(0,2).map(c=>c.name).join(', ')}</small></article>
 </div>
 <section className="fat-panel"><div className="fat-panel-head"><h2>Куда отправить</h2><div className="fat-segmented" role="group" aria-label="Запас на">{data.choices.map(d=><button key={d} aria-pressed={days===d} onClick={()=>setDays(d)}>на {d} дн.</button>)}</div></div>
  <ul className="fat-warehouses fat-regions">{data.clusters.map(c=><li key={c.name}><button className="fat-link-button" aria-pressed={cluster===c.name} onClick={()=>setCluster(cluster===c.name?'all':c.name)}>{c.name}<small>{c.products} тов.</small></button><i style={{width:Math.max(2,c.units*100/Math.max(1,data.clusters[0]?.units??1))+'%',background:PROVIDER_COLORS.ozon}}/><strong>{number(c.units)}</strong></li>)}</ul>
  {!data.clusters.length&&<p className="fat-muted">Запаса во всех регионах хватает на {data.days} дн.</p>}
 </section>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>{cluster==='all'?'Все регионы':cluster} · {number(selected)} шт.</h2><div className="fat-row">{cluster!=='all'&&<Button variant="secondary" onClick={()=>setCluster('all')}>Все регионы</Button>}<label className="fat-check"><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/>Показать товары, которых хватает</label><Button variant="secondary" onClick={exportRows} disabled={!selected}><Download size={16} aria-hidden="true"/>Скачать CSV</Button></div></div>
  {rows.length?<div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales fat-plan"><thead><tr><th>Товар</th><th className="fat-num">В день</th><th className="fat-num">На Ozon</th><th className="fat-num" title="В пути и в принятых заявках">В пути</th><th>Отправить по регионам, шт.</th><th className="fat-num">Итого</th></tr></thead>
  <tbody>{rows.map(i=>{const ship=i.lines.reduce((s,l)=>s+l.ship,0);return <tr key={i.external_sku}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link href={'/products/'+i.id+'/stock'}>{i.name}</Link><small>{i.article}{i.unit_factor>1&&` · набор ${i.unit_factor} шт.`}{i.own_share>0&&` · ${i.own_share} % продаж со своего склада`}{i.estimated&&' · регионы по средним Ozon'}</small></div></div></td>
   <td className="fat-num" data-label="Продаж в день">{number(i.daily)}</td><td className="fat-num" data-label="На складах Ozon">{number(i.available)}</td><td className="fat-num" data-label="В пути">{i.incoming?number(i.incoming):<span className="fat-muted">—</span>}</td>
   <td data-label="По регионам"><ul className="fat-plan-lines">{i.lines.filter(l=>l.ship>0||all).slice(0,cluster==='all'?6:1).map(l=><li key={l.cluster} title={`Продаж в регионе ≈ ${l.daily} в день · есть ${l.available} шт. · в пути ${l.incoming} шт.${l.deficit?' · Ozon отмечает дефицит':''}`}><span className={l.deficit?'fat-dot fat-dot-warning':'fat-dot'} aria-hidden="true"/>{l.cluster}<strong>{l.ship?number(l.ship):'хватает'}</strong></li>)}{cluster==='all'&&i.lines.filter(l=>l.ship>0).length>6&&<li className="fat-muted">и ещё {i.lines.filter(l=>l.ship>0).length-6}</li>}</ul></td>
   <td className="fat-num" data-label="Итого"><strong>{ship?number(ship):'—'}</strong></td></tr>;})}</tbody></table></div>
  :<EmptyState title="Отправлять нечего" description={`Запаса хватает на ${data.days} дн. по выбранному региону.`}/>}
 </section>
 <p className="fat-muted fat-footnote">Расчёт: продажи на Ozon за 28 дней до {data.until} (со складов Ozon и со своего склада вместе — товар на складе Ozon обслуживает оба потока), разделённые по регионам по долям спроса, которые показывает Ozon. Из потребности вычитается остаток в регионе, товар в пути и в принятых заявках. Строки меньше {data.minimum} шт. не включаются. Оранжевая точка — Ozon сам отмечает дефицит в регионе; подробности — при наведении на строку. Количество — в единицах предложения Ozon (набор — одна единица). Остатки обновлены {timestamp(data.updated_at)}. Заявку на поставку создаёт менеджер в кабинете Ozon.</p>
 </>;}
