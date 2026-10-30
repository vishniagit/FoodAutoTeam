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
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {StateDot,Summary,none} from './ProductList';
import workspace from './ProductWorkspace.module.css';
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
 const header=<EntityHeader title="Готовность товаров" description="Недостающие данные и следующий шаг по каждому товару" menu={<Button variant="ghost" disabled={query.isFetching} onClick={event=>{event.currentTarget.closest('details')?.removeAttribute('open');void query.refetch()}}>Обновить проверку</Button>}/>;
 const context=sku&&<ProductScope sku={sku}/>;
 const all=query.data,items=(all?.items??[]).filter(item=>!sku||item.sku_id===sku),ready=items.filter(readinessComplete).length;
 const checks=(all?.checks??[]).map(check=>({...check,missing:items.filter(item=>item.checks.some(x=>x.key===check.key&&!x.ok)).length})),labels=Object.fromEntries(checks.map(c=>[c.key,c.label]));
 const words=q.toLocaleLowerCase('ru').split(/\s+/).filter(Boolean),shown=failing(items,view).filter(i=>words.every(w=>(i.name+' '+i.code).toLocaleLowerCase('ru').includes(w)));
 const mobileRows=useMobileRows(shown,[sku,view,q].join('|'),30);
 if(query.isPending)return <>{header}{context}{!sku&&<ProductGuide section="readiness"/>}<Skeleton/></>;
 if(!all)return <>{header}{context}{!sku&&<ProductGuide section="readiness"/>}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const reset=()=>{setQ('');setView(sku?'all':'open')};const filtered=!!q.trim()||!['open',sku?'all':'open'].includes(view);
 const href=(path:string,id:string)=>productWorkspaceHref(path,id,params??new URLSearchParams());
 const columns:ColumnDef<Item>[]=[
  {id:'name',header:'Товар',cell:({row:{original:i}})=><span className={workspace.name}><Link className="fat-link" href={productHref(i.sku_id,params??new URLSearchParams())}>{i.name}</Link><small className={workspace.sub}>{i.code}</small></span>},
  {id:'state',header:'Готовность',meta:{help:{id:'readiness.progress'}},cell:({row:{original:i}})=>{const complete=readinessComplete(i);return <><StateDot tone={complete?'success':'warning'}>{i.total===0?'Нет доступных проверок':complete?'Проверки пройдены':'Нужны данные'}</StateDot>{i.total>0&&<details className={workspace.more}><summary>{i.done} из {i.total}{all.limited_checks?.length?' доступных':''} · все проверки</summary><ul className={own.checks}>{i.checks.map(c=><li key={c.key} data-ok={c.ok}><span aria-hidden="true">{c.ok?<CircleCheck size={15}/>:<CircleAlert size={15}/>}</span><Link className="fat-link" href={href(c.href,i.sku_id)}>{labels[c.key]??c.key}</Link><small>{c.note}</small></li>)}</ul></details>}</>;}},
  {id:'missing',header:'Осталось заполнить',cell:({row:{original:i}})=>{const missing=i.checks.filter(c=>!c.ok);return missing.length?<span className={workspace.inline}>{missing.map((c,n)=><span key={c.key}>{n>0&&', '}<Link className="fat-link" href={href(c.href,i.sku_id)}>{labels[c.key]??c.key}</Link></span>)}</span>:none;}},
  ...(items.some(i=>i.content_ready!=null)?[{id:'content',header:'Контент',meta:{help:{id:'readiness.content'}},cell:({row:{original:i}})=>i.content_ready==null?<span className={workspace.none} title="Нет доступа к проверке">—</span>:<Link className="fat-link" href={href('/products/content',i.sku_id)}>{i.content_ready?'есть утверждённые материалы':'нужно подготовить и согласовать'}</Link>} satisfies ColumnDef<Item>]:[]),
 ];
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{context}{!sku&&<ProductGuide section="readiness"/>}
  {!!all.limited_checks?.length&&<p className={ops.notice}>Проверка ограничена вашими правами. Недоступны: {all.limited_checks.join(', ')}. Готовность рассчитана по доступным проверкам.</p>}
  <Summary items={[{label:'Товаров в проверке',value:items.length,help:<ContextHelp help={{id:'readiness.total',context:{value:items.length,unit:'number'}}}/>},{label:all.limited_checks?.length?'Пройдены доступные проверки':'Все проверки пройдены',value:ready,tone:'success',help:<ContextHelp help={{id:'readiness.passed',context:{value:ready,unit:'number',warnings:all.limited_checks?.length?['Недоступны проверки: '+all.limited_checks.join(', ')]:[]}}}/>},{label:'Требуют внимания',value:items.length-ready,tone:'warning',help:<ContextHelp help={{id:'readiness.attention',context:{value:items.length-ready,unit:'number'}}}/>}]}/>
  <label className={own.pick}><span className="fat-sr">Проверка</span><select value={view} onChange={e=>setView(e.target.value)}><option value="open">Не готовы · {items.length-ready}</option>{checks.map(c=><option key={c.key} value={c.key}>{c.label} · {c.missing}</option>)}<option value="all">Все · {items.length}</option></select></label>
  <div className={'fat-chips '+own.chips} role="group" aria-label="Проверки"><button className="fat-control" aria-pressed={view==='open'} onClick={()=>setView('open')}>Не готовы · {items.length-ready}</button>{checks.map(c=><button className="fat-control" key={c.key} aria-pressed={view===c.key} onClick={()=>setView(c.key)}>{c.label} · {c.missing}</button>)}<button className="fat-control" aria-pressed={view==='all'} onClick={()=>setView('all')}>Все · {items.length}</button></div>
  <div className={ops.toolbar}><SearchInput type="search" label="Поиск товара" value={q} onValueChange={setQ} maxLength={160} placeholder="Товар или артикул"/>{(q||filtered)&&<Button variant="secondary" onClick={reset}>Сбросить фильтры</Button>}</div>
  <div className={ops.resultCount}><div><ListCount shown={mobileRows.shown} total={items.length}/>{query.isFetching&&<span>Обновляем проверку…</span>}</div><span>Контент проверяется отдельно</span></div>
  {shown.length?<DataTable data={mobileRows.rows} columns={columns} label="Готовность товаров" rowId={i=>i.sku_id} sortable={false} stickyHeader={false} mobileCards frameClassName={own.cards} rowProps={()=>({'data-ui':'record-card'})}/>:<EmptyState title={!items.length?(sku?'Нет данных по выбранному товару':'Товаров нет'):q.trim()?'Ничего не найдено':view==='open'?'Все проверки пройдены':'В этом фильтре товаров нет'} description={!items.length?'Выберите товар в каталоге для проверки готовности.':q.trim()?'Измените запрос или сбросьте фильтры.':view==='open'?'У товаров пройдены все доступные проверки. Отдельно проверьте контент и ограничения доступа.':'Выберите другую проверку или покажите все товары.'} action={items.length?<Button variant="secondary" onClick={()=>{setQ('');setView('all')}}>Показать все товары</Button>:<Link className="fat-button fat-button-secondary" href="/products">Открыть каталог</Link>}/>}
 <MobileListMore remaining={mobileRows.remaining} step={mobileRows.step} onMore={mobileRows.more}/></>;}

import {ContextHelp} from '../../ui/ContextHelp';
