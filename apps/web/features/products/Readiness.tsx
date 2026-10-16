'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import list from './Pipeline.module.css';
import own from './Readiness.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
import {CircleCheck,CircleAlert} from 'lucide-react';
type Check={key:string;ok:boolean;note:string;href:string};
type Item={sku_id:string;name:string;code:string;checks:Check[];done:number;total:number};
type Data={items:Item[];checks:{key:string;label:string;missing:number}[];ready:number};
/** Products that fail the chosen check, or all not fully ready when none is chosen. */
export function failing(items:Item[],key:string){return items.filter(i=>key==='all'?true:key==='open'?i.done<i.total:i.checks.some(c=>c.key===key&&!c.ok));}
/** Products ready for selling: food information, quality documents, suppliers and lots in one place. */
export function Readiness(){const [view,setView]=useState('open');const [q,setQ]=useState('');
 const query=useQuery({queryKey:['readiness'],queryFn:()=>api<Data>('/v2/products/readiness')});
 const header=<EntityHeader title="Готовность товаров" description="Что мешает товару продаваться без риска: пищевая информация, документы, поставщики и партии"/>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,labels=Object.fromEntries(d.checks.map(c=>[c.key,c.label]));
 const words=q.toLowerCase().split(/\s+/).filter(Boolean);
 const shown=failing(d.items,view).filter(i=>words.every(w=>(i.name+' '+i.code).toLowerCase().includes(w)));
 return <>{header}<SectionTabs/>
  <div className={own.summary}><span>Готовы полностью <b>{d.ready}</b> из {d.items.length}</span>{d.checks.filter(c=>c.missing).map(c=><span key={c.key}>{c.label}: не хватает у <b>{c.missing}</b></span>)}</div>
  <div className={own.tools}><div className="fat-chips" role="group" aria-label="Проверки"><button className="fat-control" aria-pressed={view==='open'} onClick={()=>setView('open')}>Не готовы · {d.items.length-d.ready}</button>
   {d.checks.map(c=><button className="fat-control" key={c.key} aria-pressed={view===c.key} onClick={()=>setView(c.key)}>{c.label} · {c.missing}</button>)}<button className="fat-control" aria-pressed={view==='all'} onClick={()=>setView('all')}>Все · {d.items.length}</button></div>
   <input type="search" value={q} onChange={e=>setQ(e.target.value)} placeholder="Товар или артикул" aria-label="Поиск товара"/></div>
  {shown.length?<ul className={list.list}>{shown.map(i=><li key={i.sku_id} className={list.item}><div className={list.body}>
   <div className={list.head}><Link className="fat-link" href={'/products/'+i.sku_id}><strong>{i.name}</strong></Link><span className={own.score} data-full={i.done===i.total}>{i.done} из {i.total}</span></div>
   <small className={list.meta}><span>{i.code}</span></small>
   <ul className={own.checks}>{i.checks.map(c=><li key={c.key} data-ok={c.ok}><span aria-hidden>{c.ok?<CircleCheck size={15} strokeWidth={1.8}/>:<CircleAlert size={15} strokeWidth={1.8}/>}</span><Link className="fat-link" href={c.href}>{labels[c.key]}</Link><small>{c.note}</small></li>)}</ul>
  </div></li>)}</ul>:<EmptyState title={d.items.length?'Здесь пусто':'Товаров нет'} description={view==='open'?'Все товары готовы.':'В этом фильтре товаров нет.'}/>}
 </>;}
