'use client';
import {ProductGuide} from './ProductGuide';
import {ProductScope} from './ProductScope';
import {useSearchParams} from 'next/navigation';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {productHref} from '../../lib/productContext';
import {productWorkspaceHref,productWorkspaceScope} from './productWorkspace';
import {useSession} from '../workspace/AppShell';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {useMobileRows,MobileListMore} from '../../ui/MobileList';
import {ListCount} from '../../ui/ListToolbar';
import {SearchInput} from '../../ui/SearchInput';
import own from './Readiness.module.css';
import ops from './ProductOperations.module.css';
import {CircleCheck,CircleAlert} from 'lucide-react';
type Check={key:string;ok:boolean;note:string;href:string};
type Item={sku_id:string;name:string;code:string;content_ready?:boolean|null;checks:Check[];done:number;total:number};
type Data={limited_checks?:string[];items:Item[];checks:{key:string;label:string;missing:number}[];ready:number};
export const readinessComplete=(item:Pick<Item,'done'|'total'>)=>item.total>0&&item.done===item.total;
/** Unknown or incomplete checks remain in the attention queue. */
export function failing(items:Item[],key:string){return items.filter(i=>key==='all'?true:key==='open'?!readinessComplete(i):i.checks.some(c=>c.key===key&&!c.ok));}
export function Readiness(){const params=useSearchParams(),user=useSession();return <ReadinessWorkspace key={productWorkspaceScope(user)+'|'+(params?.get('sku')??'all')} sku={params?.get('sku')??undefined}/>;}
function ReadinessWorkspace({sku}:{sku?:string}){const params=useSearchParams(),user=useSession(),[view,setView]=useState(sku?'all':'open'),[q,setQ]=useState('');
 const query=useQuery({queryKey:['readiness',productWorkspaceScope(user)],queryFn:()=>api<Data>('/v2/products/readiness')});
 const header=<EntityHeader title="Готовность товаров" description="Недостающие данные и следующий шаг по каждому товару" action={<Button variant="secondary" disabled={query.isFetching} onClick={()=>void query.refetch()}>Обновить проверку</Button>}/>;
 const context=sku&&<ProductScope sku={sku}/>;
 const all=query.data,items=(all?.items??[]).filter(item=>!sku||item.sku_id===sku),ready=items.filter(readinessComplete).length;
 const checks=(all?.checks??[]).map(check=>({...check,missing:items.filter(item=>item.checks.some(x=>x.key===check.key&&!x.ok)).length})),labels=Object.fromEntries(checks.map(c=>[c.key,c.label]));
 const words=q.toLocaleLowerCase('ru').split(/\s+/).filter(Boolean),shown=failing(items,view).filter(i=>words.every(w=>(i.name+' '+i.code).toLocaleLowerCase('ru').includes(w)));
 const mobileRows=useMobileRows(shown,[sku,view,q].join('|'),30);
 if(query.isPending)return <>{header}{context}{!sku&&<ProductGuide section="readiness"/>}<Skeleton/></>;
 if(!all)return <>{header}{context}{!sku&&<ProductGuide section="readiness"/>}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const reset=()=>{setQ('');setView(sku?'all':'open')};const filtered=!!q.trim()||!['open',sku?'all':'open'].includes(view);
 const href=(path:string,id:string)=>productWorkspaceHref(path,id,params??new URLSearchParams());
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{context}{!sku&&<ProductGuide section="readiness"/>}
  {!!all.limited_checks?.length&&<p className={ops.notice}>Проверка ограничена вашими правами. Недоступны: {all.limited_checks.join(', ')}. Готовность рассчитана по доступным проверкам.</p>}
  <div className={ops.summary} data-ui="metrics"><article data-help-anchor><span>Товаров в проверке<ContextHelp help={{id:'readiness.total',context:{value:items.length,unit:'number'}}}/></span><strong data-ui="metric-value">{items.length}</strong></article><article data-tone="success"><span>{all.limited_checks?.length?'Пройдены доступные проверки':'Все проверки пройдены'}<ContextHelp help={{id:'readiness.passed',context:{value:ready,unit:'number',warnings:all.limited_checks?.length?['Недоступны проверки: '+all.limited_checks.join(', ')]:[]}}}/></span><strong data-ui="metric-value">{ready}</strong></article><article data-help-anchor data-tone="warning"><span>Требуют внимания<ContextHelp help={{id:'readiness.attention',context:{value:items.length-ready,unit:'number'}}}/></span><strong data-ui="metric-value">{items.length-ready}</strong></article></div>
  <div className="fat-chips" role="group" aria-label="Проверки"><button className="fat-control" aria-pressed={view==='open'} onClick={()=>setView('open')}>Не готовы · {items.length-ready}</button>{checks.map(c=><button className="fat-control" key={c.key} aria-pressed={view===c.key} onClick={()=>setView(c.key)}>{c.label} · {c.missing}</button>)}<button className="fat-control" aria-pressed={view==='all'} onClick={()=>setView('all')}>Все · {items.length}</button></div>
  <div className={ops.toolbar}><SearchInput type="search" label="Поиск товара" value={q} onValueChange={setQ} maxLength={160} placeholder="Товар или артикул"/>{(q||filtered)&&<Button variant="secondary" onClick={reset}>Сбросить фильтры</Button>}</div>
  <div className={ops.resultCount}><div><ListCount shown={mobileRows.shown} total={items.length}/>{query.isFetching&&<span>Обновляем проверку…</span>}</div><span>Контент проверяется отдельно</span></div>
  {shown.length?<ul className={ops.list}>{mobileRows.rows.map(i=>{const complete=readinessComplete(i),missing=i.checks.filter(c=>!c.ok),next=missing[0];return <li key={i.sku_id} className={ops.item} data-ui="record-card"><div className={ops.head}><div><Link className="fat-link" href={productHref(i.sku_id,params??new URLSearchParams())}><strong>{i.name}</strong></Link><Badge tone={complete?'success':'warning'}>{i.total===0?'Нет доступных проверок':complete?'Проверки пройдены':'Нужны данные'}</Badge></div><small className={ops.subtle}>{i.code}</small></div>
   <div className={ops.progress} data-help-anchor data-full={complete}>{i.total>0&&<progress max={i.total} value={i.done} aria-label={'Готовность: '+i.name}/>}<span><ContextHelp help={{id:'readiness.progress',context:{value:i.done,unit:'number',calculation:i.done+' из '+i.total+' доступных проверок'}}}/>{i.done} из {i.total}{all.limited_checks?.length?' доступных проверок':''}</span></div>
   {missing.length>0&&<p className={ops.next}><strong>Осталось:</strong> {missing.map(c=>labels[c.key]??c.key).join(', ')}</p>}
   <details className={ops.details}><summary>Все проверки · {i.total}</summary><ul className={own.checks}>{i.checks.map(c=><li key={c.key} data-ok={c.ok}><span aria-hidden="true">{c.ok?<CircleCheck size={15}/>:<CircleAlert size={15}/>}</span><Link className="fat-link" href={href(c.href,i.sku_id)}>{labels[c.key]??c.key}</Link><small>{c.note}</small></li>)}</ul></details>
   <div className={ops.footer}><p>Контент:<ContextHelp help={{id:'readiness.content'}}/> {i.content_ready==null?'нет доступа к проверке':<Link className="fat-link" href={href('/products/content',i.sku_id)}>{i.content_ready?'есть утверждённые материалы':'нужно подготовить и согласовать'}</Link>}</p><div className={ops.actions}>{next?<Link className="fat-button fat-button-secondary" href={href(next.href,i.sku_id)}>{labels[next.key]??'Заполнить данные'}</Link>:<Link className="fat-button fat-button-secondary" href={productHref(i.sku_id,params??new URLSearchParams())}>Карточка товара</Link>}</div></div>
  </li>})}</ul>:<EmptyState title={!items.length?(sku?'Нет данных по выбранному товару':'Товаров нет'):q.trim()?'Ничего не найдено':view==='open'?'Все проверки пройдены':'В этом фильтре товаров нет'} description={!items.length?'Выберите товар в каталоге для проверки готовности.':q.trim()?'Измените запрос или сбросьте фильтры.':view==='open'?'У товаров пройдены все доступные проверки. Отдельно проверьте контент и ограничения доступа.':'Выберите другую проверку или покажите все товары.'} action={items.length?<Button variant="secondary" onClick={()=>{setQ('');setView('all')}}>Показать все товары</Button>:<Link className="fat-button fat-button-secondary" href="/products">Открыть каталог</Link>}/>}
 <MobileListMore remaining={mobileRows.remaining} step={mobileRows.step} onMore={mobileRows.more}/></>;}

import {ContextHelp} from '../../ui/ContextHelp';
