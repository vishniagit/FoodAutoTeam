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
type Score={rating:number|null;groups:{key:string;name:string;rating:number;weight:number;improve:string[];gain:number}[]};
type Card={provider:'wb'|'ozon';content_rating?:Score|null;external_id:string;ref:string;sku_id:string|null;name:string;code:string;subject:string;photo_url:string|null;photos:number;description:number;video:boolean;units_week:number;issues:Issue[];errors:number;warnings:number;url:string};
type Data={loaded_at:string|null;items:Card[];summary:Record<string,number>;cards:number;clean:number;providers:{wb:{cards:number;clean:number;loaded_at:string|null};ozon:{cards:number;clean:number;loaded_at:string|null;content_rating:number|null;low_rating:number}};issues:{code:string;level:string;title:string}[];limitation:string};
const TONE:Record<string,string>={error:'error',warning:'warning',info:'neutral'};
const NAME={wb:'WB',ozon:'Ozon'} as const;
const LOW=60;
// What to add first: the group that would add the most points.
function ScoreCell({s}:{s:Score}){const next=s.groups.find(g=>g.gain>0&&g.improve.length);
 return <><span className={s.rating!==null&&s.rating<LOW?'fat-negative':''}>{s.rating===null?'—':number(s.rating)}</span>{next&&<small title={next.name}>+{number(next.gain)}: {next.improve.slice(0,3).join(', ').toLowerCase()}</small>}</>;}
export function ContentAudit(){const user=useSession(),path=usePathname();const [filter,setFilter]=useState('problems'),[provider,setProvider]=useState<'all'|'wb'|'ozon'>('all');
 const query=useQuery({queryKey:['content-audit'],queryFn:()=>api<Data>('/v2/products/content-audit')});
 const tabs=routes.filter(i=>(i.href==='/products'||i.href.startsWith('/products/'))&&allowed(i,user.permissions)).map(i=>i.href==='/products'?{...i,label:'Реестр'}:i);
 const header=<EntityHeader title="Контент карточек" description="Что поправить в карточках WB и Ozon: фото, описание, характеристики для продуктов питания, документы, модерация и габариты"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.cards)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Карточки ещё не загружены" description="Карточки приходят с потоком «Каталог» WB и Ozon." href="/settings/integrations" label="Подключения"/></>;
 const items=d.items.filter(i=>provider==='all'||i.provider===provider);
 const low=(i:Card)=>i.content_rating?.rating!=null&&i.content_rating.rating<LOW;
 const rows=items.filter(i=>filter==='all'?true:filter==='problems'?i.errors+i.warnings>0:filter==='low_rating'?low(i):i.issues.some(x=>x.code===filter));
 const rated=provider!=='wb'&&d.providers.ozon.content_rating!==null;
 const withErrors=items.filter(i=>i.errors).length,clean=items.filter(i=>!i.errors&&!i.warnings).length;
 const count=(code:string)=>items.filter(i=>i.issues.some(x=>x.code===code)).length;
 const loaded=(['wb','ozon'] as const).filter(p=>d.providers[p].cards).map(p=>NAME[p]+' — '+timestamp(d.providers[p].loaded_at)).join(', ');
 return <>{header}<Tabs active={path} items={tabs}/>
 <p className="fat-notice">{d.limitation} Данные на: {loaded}; карточки обновляются раз в сутки.</p>
 <div className="fat-chips" role="group" aria-label="Площадка">{(['all','wb','ozon'] as const).filter(p=>p==='all'||d.providers[p].cards).map(p=><button key={p} aria-pressed={provider===p} onClick={()=>setProvider(p)}>{p==='all'?'Все площадки':NAME[p]} · {p==='all'?d.cards:d.providers[p].cards}</button>)}</div>
 <div className="fat-kpis">
  <article className="fat-kpi"><span>Карточек</span><strong>{items.length}</strong><small>без замечаний — {clean}</small></article>
  <article className={'fat-kpi'+(withErrors?' fat-kpi-alert':'')}><span>С ошибками</span><strong>{withErrors}</strong><small>нет фото или описания, документы, модерация, габариты</small></article>
  <article className={'fat-kpi'+(count('documents')+count('moderation')?' fat-kpi-alert':'')}><span>Не прошли проверку площадки</span><strong>{count('documents')+count('moderation')}</strong><small>документы WB, модерация Ozon</small></article>
  <article className="fat-kpi"><span>Не заполнены характеристики</span><strong>{count('missing_fields')}</strong><small>состав, срок, КБЖУ, вес, декларация</small></article>
  {rated&&<article className="fat-kpi"><span>Рейтинг контента Ozon</span><strong>{number(d.providers.ozon.content_rating??0)}</strong><small>в среднем из 100; ниже {LOW} — у {d.providers.ozon.low_rating}</small></article>}
 </div>
 <div className="fat-chips" role="group" aria-label="Показать">
  <button aria-pressed={filter==='problems'} onClick={()=>setFilter('problems')}>С замечаниями · {items.length-clean}</button>
  {d.issues.filter(i=>count(i.code)).map(i=><button key={i.code} aria-pressed={filter===i.code} onClick={()=>setFilter(i.code)}>{i.title} · {count(i.code)}</button>)}
  {rated&&d.providers.ozon.low_rating>0&&<button aria-pressed={filter==='low_rating'} onClick={()=>setFilter('low_rating')}>Рейтинг Ozon ниже {LOW} · {d.providers.ozon.low_rating}</button>}
  <button aria-pressed={filter==='all'} onClick={()=>setFilter('all')}>Все · {items.length}</button>
 </div>
 <section className="fat-panel fat-flush">{rows.length?<div className="fat-table-wrap fat-borderless" style={{borderTop:0}}><table className="fat-table fat-sales"><thead><tr><th>Карточка</th><th className="fat-num">Продано за неделю</th><th className="fat-num">Фото</th><th className="fat-num">Описание, знаков</th>{rated&&<th className="fat-num">Рейтинг Ozon</th>}<th>Что поправить</th><th></th></tr></thead>
  <tbody>{rows.map(c=><tr key={c.ref}><td><div className="fat-product-cell">{c.photo_url?<Image src={c.photo_url} alt="" width={40} height={53} unoptimized/>:<span className="fat-photo-empty"/>}<div>{c.sku_id?<Link href={'/products/'+c.sku_id}>{c.name}</Link>:<span>{c.name}</span>}<small>{[c.subject,c.code,NAME[c.provider]+' '+c.external_id].filter(Boolean).join(' · ')}</small></div></div></td>
   <td className="fat-num" data-label="За неделю">{c.units_week?number(c.units_week):<span className="fat-muted">0</span>}</td>
   <td className="fat-num" data-label="Фото">{c.photos}{c.video&&<small>есть видео</small>}</td>
   <td className="fat-num" data-label="Описание">{number(c.description)}</td>
   {rated&&<td className="fat-num" data-label="Рейтинг Ozon">{c.content_rating?<ScoreCell s={c.content_rating}/>:<span className="fat-muted">—</span>}</td>}
   <td data-label="Что поправить"><ul className="fat-issues">{c.issues.filter(x=>x.level!=='info').map(x=><li key={x.code}><Badge tone={TONE[x.level]}>{x.title}</Badge>{x.detail&&<small>{x.detail}</small>}</li>)}{!c.errors&&!c.warnings&&<li className="fat-muted">всё заполнено</li>}</ul></td>
   <td data-label=""><a href={c.url} target="_blank" rel="noreferrer">на {NAME[c.provider]} ↗</a></td></tr>)}</tbody></table></div>
  :<EmptyState title="Замечаний нет" description="По выбранному фильтру карточек нет."/>}</section>
 <p className="fat-muted fat-footnote">Проверки: фото (не меньше 5), описание (от 1 000 знаков), характеристики, обязательные для продуктов питания (состав, срок годности, вес или объём, калорийность, белки, жиры и углеводы, номер декларации), статус документов в WB и срок действия декларации, модерация Ozon, габариты. Если в карточке Ozon есть rich-контент, короткое описание не считается замечанием. Рейтинг Ozon — оценка контента самим Ozon (медиа, описание, остальные характеристики); под ним — сколько баллов добавит группа и что в ней заполнить. Видео не считается ошибкой. Править карточки — в кабинетах площадок; сайт сам на площадки не пишет.</p>
 </>;}
