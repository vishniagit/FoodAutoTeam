'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {QualityDocs} from './QualityDocs';
import {Badge,Button,EmptyState,ErrorState,Skeleton,Select} from '../../ui';
import {useSession} from '../workspace/AppShell';
import {AiDraft} from '../../ui/AiDraft';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import {StateDot} from './ProductList';
import type {ColumnDef} from '@tanstack/react-table';
type Issue={code:string;level:'error'|'warning'|'info';title:string;detail:string};
type Group={key:string;name:string;rating:number;weight:number;improve:string[];gain:number};
type Declaration={number:string|null;registered:string|null;until:string|null;expired:boolean;expiring:boolean;verdict:string|null};
type OpenTask={id:string;title:string;role:string;status:string};
export type ContentCard={provider:'wb'|'ozon';account_id?:string;account?:string;external_id:string;task_ref:string;name:string;code:string;subject:string;photo_url:string|null;photos:number;description:number;video:boolean;units_week:number;issues:Issue[];errors:number;warnings:number;url:string;
 facts:{label:string;value:string|null}[];declaration:Declaration|null;content_rating?:{rating:number|null;groups:Group[]}|null;task?:OpenTask|null};
const NAME={wb:'WB',ozon:'Ozon'} as const;
const ROLES={designer:'Дизайнеру',product_manager:'Продакт-менеджеру'} as const;
const ROLE_NAME:Record<string,string>={designer:'дизайнер',product_manager:'продакт-менеджер'};
const TONE:Record<string,string>={error:'error',warning:'warning',info:'neutral'};
const day=(value:string|null)=>value?new Date(value+'T00:00:00').toLocaleDateString('ru-RU'):'—';
// Photos, video and rich content go to the designer; texts and characteristics to the product manager.
const VISUAL=new Set(['no_photos','few_photos','no_video']);
export function suggestedRole(c:Pick<ContentCard,'issues'>):'designer'|'product_manager'{const real=c.issues.filter(i=>i.level!=='info');return real.length&&real.every(i=>VISUAL.has(i.code))||!real.length?'designer':'product_manager';}
export function ContentTaskForm({card,done}:{card:ContentCard;done?:()=>void}){const client=useQueryClient();const [role,setRole]=useState(suggestedRole(card)),[note,setNote]=useState('');
 const task=useMutation({mutationFn:()=>api<{task_id:string;title:string}>('/v2/products/content/task','POST',{ref:card.task_ref,role,note}),onSuccess:()=>{void client.invalidateQueries({queryKey:['product-content']});void client.invalidateQueries({queryKey:['tasks-v2']});done?.();}});
 if(task.data)return <p className="fat-notice">Задача создана: <Link className="fat-link" href={'/tasks/'+task.data.task_id}>{task.data.title}</Link></p>;
 return <GuardedForm draft={{role,note}} busy={task.isPending} error={task.error} unsafeCreate reviewHref="/tasks?view=open" className="fat-template-form" onSubmit={e=>{e.preventDefault();return task.mutateAsync()}}><p className="fat-muted">Сайт не правит карточки на площадках. В задачу попадёт всё, что нашла проверка{card.content_rating?' и подсказки Ozon':''}; комментарий заменит этот список.</p>
  <Select label="Кому" value={role} onChange={e=>setRole(e.target.value as typeof role)}>{Object.entries(ROLES).map(([k,v])=><option key={k} value={k}>{v}</option>)}</Select>
  <label>Комментарий<input value={note} maxLength={300} onChange={e=>setNote(e.target.value)} placeholder="Например: снять 3 фото состава и упаковки"/></label>
  <div className="fat-row"><Button type="submit" disabled={task.isPending}>Поставить задачу</Button></div>{task.error&&<ErrorState error={task.error}/>}</GuardedForm>;}
export function ContentTaskButton({card}:{card:ContentCard}){const [open,setOpen]=useState(false);
 return <><Button variant="secondary" onClick={()=>setOpen(true)}>Задача</Button><Dialog open={open} onOpenChange={setOpen} title={'Задача по карточке '+NAME[card.provider]+' '+card.external_id+(card.account?' · '+card.account:'')}><ContentTaskForm card={card}/></Dialog></>;}
function Card({c}:{c:ContentCard}){const user=useSession();const canWrite=user.permissions.includes('content.write');const real=c.issues.filter(i=>i.level!=='info');const r=c.content_rating;
 return <section className="fat-panel fat-content-card">
  <div className="fat-panel-head"><h2><Badge tone={c.provider}>{NAME[c.provider]}</Badge> {c.external_id}</h2><a className="fat-button fat-button-secondary" href={c.url} target="_blank" rel="noreferrer">открыть на {NAME[c.provider]} ↗</a></div>
  {c.account&&<p className="fat-muted">Кабинет: {c.account}</p>}
  <div className="fat-product-cell">{c.photo_url?<Image src={c.photo_url} alt="" width={48} height={64} unoptimized/>:<span className="fat-photo-empty"/>}<div><span>{c.name}</span><small>{[c.subject,c.code].filter(Boolean).join(' · ')} · фото: {c.photos}{c.video?' · есть видео':''} · описание: {number(c.description)} знаков</small></div></div>
  <HelpHeading as="h3" help={{id:'products-product-content.34715540'}}>Что поправить</HelpHeading>
  {real.length?<ul className="fat-issues">{real.map(x=><li key={x.code}><Badge tone={TONE[x.level]}>{x.title}</Badge>{x.detail&&<small>{x.detail}</small>}</li>)}</ul>:<p className="fat-muted">Проверка замечаний не нашла.</p>}
  {r&&<><HelpHeading as="h3" help={{id:'products-product-content.e4cca66e'}}>Рейтинг контента Ozon: {r.rating===null?'—':number(r.rating)} из 100</HelpHeading><dl className="fat-econ">{r.groups.map(g=><div key={g.key}><dt>{g.name} · вес {g.weight} %<ContextHelp help={{id:'products-product-content.a74cad4a'}}/></dt><dd>{number(g.rating)} из 100{g.improve.length>0&&<small>добавить: {g.improve.join(', ').toLowerCase()}{g.gain>0?` (+${number(g.gain)})`:''}</small>}</dd></div>)}</dl></>}
  <HelpHeading as="h3" help={{id:'products-product-content.e4bf066e'}}>Характеристики для покупателя</HelpHeading>
  <dl className="fat-econ">{c.facts.map(f=><div key={f.label} className={(f.value?.length??0)>60?'fat-econ-text':undefined}><dt>{f.label}</dt><dd>{f.value??<span className="fat-negative">не заполнено</span>}</dd></div>)}</dl>
  {c.task?<p className="fat-notice">Открыта задача ({ROLE_NAME[c.task.role]??c.task.role}): <Link className="fat-link" href={'/tasks/'+c.task.id}>{c.task.title}</Link></p>
   :canWrite&&<><HelpHeading as="h3" help={{id:'products-product-content.31be9d5c'}}>Передать исправление</HelpHeading><ContentTaskForm card={c}/></>}
 </section>;}
export function ProductContent({id}:{id:string}){const user=useSession();const allowed=user.permissions.includes('content.read');
 const query=useQuery({queryKey:['product-content',id],queryFn:()=>api<{cards:ContentCard[];limitation:string}>('/v2/products/'+encodeURIComponent(id)+'/content'),enabled:allowed});
 if(!allowed)return <EmptyState title="Нет доступа к контенту" description="Контент карточек виден дизайнеру, продакт-менеджеру и руководителю."/>;
 if(query.isPending)return <Skeleton/>;if(query.error&&!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const cards=query.data.cards;
 const draft=<AiDraft taskCode="content_draft" subjectId={id} title="Черновик карточки с ИИ"/>;
 if(!cards.length)return <>{draft}<EmptyState title="Карточек площадок нет" description="Товар не связан с карточками WB и Ozon из последней загрузки каталога." href={'/products/'+id+'/channels'} label="Маркетплейсы товара"/></>;
 return <>{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{draft}<Link className="fat-button fat-button-primary" href={'/products/content?sku='+id}>Подготовить и согласовать материалы</Link><p className="fat-notice">{query.data.limitation} Все карточки — <Link className="fat-link" href="/products/content">Товары → Контент</Link>.</p><div className="fat-grid">{cards.map(c=><Card key={c.task_ref} c={c}/>)}</div></>;}
type Documents={declarations:(Declaration&{cards:{provider:string;external_id:string;name:string;url:string;verdict:string|null}[]})[];missing:{external_id:string;name:string;url:string;verdict:string|null}[];wb_cards:number;ozon_cards:number};
const declarationColumns:ColumnDef<Documents['declarations'][number]>[]=[
 {id:'number',header:'Номер',accessorKey:'number',meta:{help:{id:'products-product-content.1bb3d154'}}},
 {id:'registered',header:'Зарегистрирована',meta:{help:{id:'products-product-content.2733f3b5'}},cell:({row:{original:x}})=><>{day(x.registered)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'products-product-content.2733f3b5'}}/></span></>},
 {id:'until',header:'Действует до',meta:{help:{id:'products-product-content.1e19a6d3'}},cell:({row:{original:x}})=><>{x.expired?<StateDot tone="error">истекла {day(x.until)}</StateDot>:x.expiring?<StateDot tone="warning">до {day(x.until)}</StateDot>:day(x.until)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'products-product-content.1e19a6d3'}}/></span></>},
 {id:'verdict',header:'Проверка WB',meta:{help:{id:'products-product-content.57a88ca0'}},cell:({row:{original:x}})=><>{x.cards.map(c=><div key={c.external_id}><StateDot tone={c.verdict==='документы приняты'?'success':c.verdict==='WB не проверял документы'?'neutral':'error'}>{c.verdict??'—'}</StateDot></div>)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'products-product-content.57a88ca0'}}/></span></>},
 {id:'cards',header:'Карточки',meta:{help:{id:'products-product-content.a0d17d23'}},cell:({row:{original:x}})=><>{x.cards.map(c=><div key={c.external_id}><a className="fat-link" href={c.url} target="_blank" rel="noreferrer">WB {c.external_id} ↗</a></div>)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'products-product-content.a0d17d23'}}/></span></>},
];
export function ProductDocuments({id}:{id:string}){const user=useSession();const query=useQuery({queryKey:['product-documents',id],queryFn:()=>api<Documents>('/v2/products/'+encodeURIComponent(id)+'/documents')});
 if(query.isPending)return <Skeleton/>;if(query.error&&!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const d=query.data;
 return <>
 {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
 {user.permissions.includes('compliance.read')&&<section className="fat-panel"><QualityDocs sku={id} embedded/></section>}
 {d.declarations.length>0?<section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'products-product-content.d388df2a'}}>Декларации соответствия</HelpHeading></div><DataTable data={d.declarations} columns={declarationColumns} label="Декларации соответствия" stickyHeader={false} sortable={false} frameClassName="fat-borderless"/></section>
  :!d.wb_cards&&<EmptyState title="Декларации из WB не загружены" description="Товар не связан с карточками WB. Загруженные командой документы показаны отдельно выше."/>}
 {d.missing.length>0&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-content.5f402718'}}>Карточки WB без номера декларации</HelpHeading><p className="fat-muted">Без декларации WB может скрыть карточку. Загрузите документ в кабинете WB: «Товары → Карточки → Документы».</p><ul className="fat-list">{d.missing.map(m=><li key={m.external_id}><a className="fat-link" href={m.url} target="_blank" rel="noreferrer">WB {m.external_id} ↗</a> <span>{m.name}</span> · <StateDot tone={m.verdict==='документы приняты'?'success':m.verdict==='WB не проверял документы'?'neutral':'error'}>{m.verdict??'—'}</StateDot></li>)}</ul></section>}
 <p className="fat-muted fat-footnote">Декларации берутся из характеристик карточек WB (обновляются раз в сутки). В карточках Ozon документов нет — они загружаются в кабинете Ozon отдельно. Протоколы испытаний и документы приёмки — <Link className="fat-link" href={'/products/documents?sku='+id}>Документы качества</Link>, <Link className="fat-link" href={'/supply/lots?sku='+id}>Документы приёмки</Link>.</p>
 </>;}
