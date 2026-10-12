'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
type Issue={code:string;level:'error'|'warning'|'info';title:string;detail:string};
type Card={nm_id:string;sku_id:string|null;name:string;code:string;subject:string;photo_url:string|null;photos:number;description:number;video:boolean;units_week:number;issues:Issue[];errors:number;warnings:number;url:string};
type Data={loaded_at:string|null;items:Card[];summary:Record<string,number>;cards:number;clean:number;issues:{code:string;level:string;title:string}[];limitation:string};
const TONE:Record<string,string>={error:'error',warning:'warning',info:'neutral'};
export function ContentAudit(){const user=useSession(),path=usePathname();const [filter,setFilter]=useState('problems');
 const query=useQuery({queryKey:['content-audit'],queryFn:()=>api<Data>('/v2/products/content-audit')});
 const tabs=routes.filter(i=>(i.href==='/products'||i.href.startsWith('/products/'))&&allowed(i,user.permissions)).map(i=>i.href==='/products'?{...i,label:'Реестр'}:i);
 const header=<EntityHeader title="Контент карточек" description="Что поправить в карточках WB: фото, описание, характеристики для продуктов питания, документы и габариты"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.cards)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Карточки WB ещё не загружены" description="Карточки приходят с потоком «Каталог» WB." href="/settings/integrations" label="Подключения"/></>;
 const rows=d.items.filter(i=>filter==='all'?true:filter==='problems'?i.errors+i.warnings>0:i.issues.some(x=>x.code===filter));
 const withErrors=d.items.filter(i=>i.errors).length;
 return <>{header}<Tabs active={path} items={tabs}/>
 <p className="fat-notice">{d.limitation} Данные WB на {timestamp(d.loaded_at)}; карточки обновляются раз в сутки.</p>
 <div className="fat-kpis">
  <article className="fat-kpi"><span>Карточек WB</span><strong>{d.cards}</strong><small>без замечаний — {d.clean}</small></article>
  <article className={'fat-kpi'+(withErrors?' fat-kpi-alert':'')}><span>С ошибками</span><strong>{withErrors}</strong><small>нет фото или описания, документы, габариты</small></article>
  <article className={'fat-kpi'+(d.summary.documents?' fat-kpi-alert':'')}><span>WB не принял документы</span><strong>{d.summary.documents??0}</strong><small>декларация соответствия не загружена или отклонена</small></article>
  <article className="fat-kpi"><span>Не заполнены характеристики</span><strong>{d.summary.missing_fields??0}</strong><small>состав, срок, КБЖУ, вес, декларация</small></article>
 </div>
 <div className="fat-chips" role="group" aria-label="Показать">
  <button aria-pressed={filter==='problems'} onClick={()=>setFilter('problems')}>С замечаниями · {d.cards-d.clean}</button>
  {d.issues.filter(i=>d.summary[i.code]).map(i=><button key={i.code} aria-pressed={filter===i.code} onClick={()=>setFilter(i.code)}>{i.title} · {d.summary[i.code]}</button>)}
  <button aria-pressed={filter==='all'} onClick={()=>setFilter('all')}>Все · {d.cards}</button>
 </div>
 <section className="fat-panel fat-flush">{rows.length?<div className="fat-table-wrap fat-borderless" style={{borderTop:0}}><table className="fat-table fat-sales"><thead><tr><th>Карточка</th><th className="fat-num">Продано за неделю</th><th className="fat-num">Фото</th><th className="fat-num">Описание, знаков</th><th>Что поправить</th><th></th></tr></thead>
  <tbody>{rows.map(c=><tr key={c.nm_id}><td><div className="fat-product-cell">{c.photo_url?<Image src={c.photo_url} alt="" width={40} height={53} unoptimized/>:<span className="fat-photo-empty"/>}<div>{c.sku_id?<Link href={'/products/'+c.sku_id}>{c.name}</Link>:<span>{c.name}</span>}<small>{c.subject} · {c.code} · WB {c.nm_id}</small></div></div></td>
   <td className="fat-num" data-label="За неделю">{c.units_week?number(c.units_week):<span className="fat-muted">0</span>}</td>
   <td className="fat-num" data-label="Фото">{c.photos}{c.video&&<small>есть видео</small>}</td>
   <td className="fat-num" data-label="Описание">{number(c.description)}</td>
   <td data-label="Что поправить"><ul className="fat-issues">{c.issues.filter(x=>x.level!=='info').map(x=><li key={x.code}><Badge tone={TONE[x.level]}>{x.title}</Badge>{x.detail&&<small>{x.detail}</small>}</li>)}{!c.errors&&!c.warnings&&<li className="fat-muted">всё заполнено</li>}</ul></td>
   <td data-label=""><a href={c.url} target="_blank" rel="noreferrer">на WB ↗</a></td></tr>)}</tbody></table></div>
  :<EmptyState title="Замечаний нет" description="По выбранному фильтру карточек нет."/>}</section>
 <p className="fat-muted fat-footnote">Проверки: фото (не меньше 5), описание (от 1 000 знаков), характеристики, обязательные для продуктов питания (состав, срок годности, вес или объём, калорийность, белки, жиры и углеводы, номер декларации), статус документов в WB, срок действия декларации и проверка габаритов. Видео не считается ошибкой. Править карточки — в кабинете WB; сайт сам в WB не пишет.</p>
 </>;}
