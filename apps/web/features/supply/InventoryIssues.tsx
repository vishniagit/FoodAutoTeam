'use client';
import {useRef,useState} from 'react';
import Link from 'next/link';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {Button,EmptyState,EntityHeader,ErrorState,Skeleton} from '../../ui';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {GuardedDialog,useFormGuard} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import {useSupplyScope} from './SupplyWorkspace';
import list from './SupplyOperations.module.css';
import styles from './InventoryIssues.module.css';

type Allocation={receipt_id:string|null;lot:string|null;expires_on:string|null;quantity:number;source_available?:boolean};
type Issue={id:string;reference:string;sku_id:string;sku_code:string|null;sku_name:string|null;quantity:number;created_at:string};
type Page={items:Issue[];has_more:boolean;next_cursor:string|null;as_of:string};
type Plan={allocations:Allocation[];shortage:number;stock:number;available:boolean;policy:string};
type IssueBody={reference:string;sku_id:string;quantity:number;purpose:string};
type Draft={product:CatalogValue|null;reference:string;quantity:string;purpose:string;frozen:IssueBody|null};
type Created={id:string;allocations:Allocation[];unchanged:boolean};
const newDraft=(sku?:string):Draft=>({product:sku?{id:sku,name:'Выбранный товар'}:null,reference:'ОТП-'+crypto.randomUUID(),quantity:'1',purpose:'',frozen:null});
const quantityValid=(value:string)=>value.trim()!==''&&Number.isInteger(Number(value))&&Number(value)>=1&&Number(value)<=10000000;

export function InventoryIssues({sku,reference}:{sku?:string;reference?:string}){
 const user=useSession(),scope=useSupplyScope();
 if(!user.permissions.includes('procurement.read'))return <EmptyState title="Нет доступа к отпуску со склада" description="Для просмотра журнала нужно право на чтение закупок."/>;
 return <IssuesWorkspace key={scope+'|'+(sku??'all')+'|'+(reference??'')} sku={sku} reference={reference}/>;
}

function IssuesWorkspace({sku,reference}:{sku?:string;reference?:string}){
 const user=useSession(),scope=useSupplyScope(),cache=useQueryClient();
 const [q,setQ]=useState(reference??''),[search,setSearch]=useState(reference??''),[pages,setPages]=useState<(string|null)[]>([null]);
 const [draft,setDraft]=useState<Draft|null>(null),[open,setOpen]=useState(false),[detail,setDetail]=useState<string|null>(null);
 const [saved,setSaved]=useState<{id:string;reference:string}|null>(null);
 useFormGuard(draft?.frozen??null,false,open||!draft?.frozen,!!draft?.frozen&&!open);
 const cursor=pages.at(-1),params=new URLSearchParams({limit:'25'});
 if(sku)params.set('sku_id',sku);if(search)params.set('q',search);if(cursor)params.set('cursor',cursor);
 const query=useQuery({queryKey:['inventory-issues',scope,sku,search,cursor],queryFn:({signal})=>api<Page>('/inventory/issues-page?'+params,'GET',undefined,{signal})});
 const write=user.permissions.includes('procurement.write'),catalog=user.permissions.includes('catalog.read');
 const start=()=>{if(!write||!catalog)return;setDraft(current=>current??newDraft(sku));setOpen(true)};
 const complete=(result:Created,reference:string)=>{
  setSaved({id:result.id,reference});setOpen(false);setDraft(null);setSearch('');setQ('');setPages([null]);
  for(const key of ['inventory-issues','lots','products','product-stock','product-supply','supply-recommendations','supply-warehouse','b2b-order-sources'])void cache.invalidateQueries({queryKey:[key]});
 };
 return <>
  <EntityHeader title="Отпуск со склада" description="Журнал фактической передачи товара со своего склада. Проведение уменьшает физический остаток и остатки годных партий." menu={<Link className="fat-link" href="/supply/lots">Партии и сроки</Link>}/>
  <div className={styles.toolbar}>
   <form className={styles.search} onSubmit={event=>{event.preventDefault();setSearch(q.trim());setPages([null])}}>
    <label>Поиск отпуска<input type="search" value={q} maxLength={120} placeholder="Товар, артикул или номер операции" onChange={event=>setQ(event.target.value)}/></label>
    <Button variant="secondary" type="submit">Найти</Button>
   </form>
   <Button variant="secondary" onClick={()=>void query.refetch()}>Обновить журнал</Button>
   {write&&<Button disabled={!catalog} onClick={start}>{draft?'Продолжить отпуск':'Новый отпуск'}</Button>}
  </div>
  {write&&!catalog&&<p className="fat-muted">Для выбора товара нужно право на чтение каталога.</p>}
  {sku&&<p className="fat-muted">Показаны отпуски выбранного товара · <Link className="fat-link" href="/supply/issues">Все отпуски</Link></p>}
  {saved&&<p role="status" className="fat-notice">Отпуск {saved.reference} проведён. <Button variant="ghost" onClick={()=>setDetail(saved.id)}>Посмотреть документ</Button></p>}
  {draft?.frozen&&!open&&<p role="status" className="fat-notice">Результат отпуска {draft.reference} требует проверки. Продолжите эту операцию или найдите её номер в журнале перед новой записью.</p>}
  {query.isPending&&<Skeleton/>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {query.data&&<>
   <p className="fat-muted">Данные на {timestamp(query.data.as_of)}. На странице до 25 операций.</p>
   {query.data.items.length?<ul className={list.list}>{query.data.items.map(row=><li key={row.id} className={list.item}>
    <div className={list.body}><div className={list.head}><strong>{row.reference}</strong><span>{number(row.quantity)} шт.</span></div>
     <small className={list.meta}>{row.sku_name?<Link className="fat-link" href={'/products/'+row.sku_id+'/stock'}>{row.sku_name}</Link>:<span>Товар недоступен</span>}<span>{row.sku_code}</span><span>{timestamp(row.created_at)}</span></small>
    </div><Button variant="secondary" onClick={()=>setDetail(row.id)}>Партии и основание</Button>
   </li>)}</ul>:<EmptyState title="Отпусков не найдено" description={search?'Измените товар, артикул или номер операции в поиске.':'Проведённые отпуски появятся в журнале с номером и распределением по партиям.'}/>}
   <div className={styles.actions}><Button variant="secondary" disabled={pages.length<2} onClick={()=>setPages(current=>current.slice(0,-1))}>Предыдущая страница</Button><span>Страница {pages.length}</span><Button variant="secondary" disabled={!query.data.has_more||!query.data.next_cursor} onClick={()=>{if(query.data.next_cursor)setPages(current=>[...current,query.data.next_cursor].slice(-50))}}>Следующая страница</Button></div>
  </>}
  <GuardedDialog open={open} onOpenChange={setOpen} title="Новый отпуск со склада" description="Подберите партии и подтвердите фактическую передачу товара.">
   {draft&&<IssueForm draft={draft} change={setDraft} done={complete}/>}
  </GuardedDialog>
  <GuardedDialog open={detail!==null} onOpenChange={value=>{if(!value)setDetail(null)}} title="Документ отпуска">{detail&&<IssueDetails id={detail}/>}</GuardedDialog>
 </>;
}

function Allocations({rows}:{rows:Allocation[]}){
 return <ul className={styles.allocations}>{rows.map((row,index)=><li key={row.receipt_id??index}>
  <strong>{row.source_available===false?'Источник партии недоступен':row.lot??'Партия не указана'}</strong><span>{number(row.quantity)} шт.</span><small>{row.expires_on?'Годен до '+row.expires_on:'Срок партии недоступен'}</small>
 </li>)}</ul>;
}

function IssueDetails({id}:{id:string}){
 const scope=useSupplyScope();
 const query=useQuery({queryKey:['inventory-issue',scope,id],queryFn:({signal})=>api<Issue&{purpose:string;allocations:Allocation[]}>('/procurement-read/issues/'+encodeURIComponent(id),'GET',undefined,{signal})});
 if(query.isPending)return <Skeleton/>;if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const row=query.data;
 return <div className={styles.form}>{query.error&&<ErrorState error={query.error}/>}<h2>{row.reference}</h2><p>{row.sku_name??'Товар недоступен'} · {number(row.quantity)} шт. · {timestamp(row.created_at)}</p><p>Основание: {row.purpose}</p><h3>Проведено по партиям</h3><Allocations rows={row.allocations}/></div>;
}

function IssueForm({draft,change,done}:{draft:Draft;change:(value:Draft|null)=>void;done:(value:Created,reference:string)=>void}){
 const user=useSession(),lock=useRef(false);
 const [busy,setBusy]=useState(false),[plan,setPlan]=useState<Plan|null>(null),[error,setError]=useState<Error|null>(null),[confirmed,setConfirmed]=useState(false),[validProduct,setValidProduct]=useState(false);
 const allowed=user.permissions.includes('procurement.write')&&user.permissions.includes('procurement.read');
 const frozen=draft.frozen;
 useFormGuard(draft,busy,false,!!frozen);
 const update=(changes:Partial<Draft>)=>{if(lock.current||frozen)return;change({...draft,...changes});setPlan(null);setConfirmed(false);setError(null)};
 const valid=!!draft.product&&validProduct&&quantityValid(draft.quantity);
 const calculate=async()=>{
  if(lock.current||!valid||frozen)return;
  lock.current=true;setBusy(true);setError(null);setPlan(null);setConfirmed(false);
  try{setPlan(await api<Plan>('/inventory/plan?'+new URLSearchParams({sku_id:draft.product!.id,quantity:String(Number(draft.quantity))})))}
  catch(value){setError(value instanceof Error?value:new Error('Не удалось рассчитать отпуск'))}
  finally{lock.current=false;setBusy(false)}
 };
 const submit=async()=>{
  if(lock.current||!allowed||!confirmed||!frozen&&(!valid||!plan?.available||draft.purpose.trim().length<3||draft.reference.trim().length<3))return;
  const body=frozen??{reference:draft.reference.trim(),sku_id:draft.product!.id,quantity:Number(draft.quantity),purpose:draft.purpose.trim()};
  lock.current=true;setBusy(true);setError(null);change({...draft,frozen:body});
  try{const result=await api<Created>('/inventory/issues','POST',body);done(result,body.reference)}
  catch(value){
   const failure=value instanceof Error?value:new Error('Не удалось подтвердить отпуск');setError(failure);
   if((failure as Error&{status?:number}).status===422){change({...draft,frozen:null});setPlan(null);setConfirmed(false)}
  }finally{lock.current=false;setBusy(false)}
 };
 return <form className={styles.form} onSubmit={event=>{event.preventDefault();void submit()}} aria-busy={busy}>
  <fieldset className={styles.fields} disabled={busy||!!frozen}>
   <CatalogField label="Товар отпуска" value={draft.product} onChange={product=>update({product})} disabled={busy||!!frozen} onValidityChange={setValidProduct}/>
   <div className={styles.pair}><label>Количество, единиц каталога<input type="number" min={1} max={10000000} step={1} required value={draft.quantity} onChange={event=>update({quantity:event.target.value})}/></label>
    <label>Номер операции<input required minLength={3} maxLength={120} value={draft.reference} onChange={event=>update({reference:event.target.value})}/></label></div>
   <label>Основание отпуска<textarea required minLength={3} maxLength={2000} rows={3} placeholder="Кому передан товар и по какому документу" value={draft.purpose} onChange={event=>update({purpose:event.target.value})}/></label>
   <Button type="button" variant="secondary" disabled={!valid||busy||!!frozen} onClick={()=>void calculate()}>Подобрать партии FEFO</Button>
  </fieldset>
  {plan&&<section className={styles.preview} aria-label="Расчёт FEFO"><h3>{plan.available?'Годный запас доступен':'Недостаточно годного запаса'}</h3><p>Физический остаток: {number(plan.stock)} шт. Нехватка по партиям: {number(plan.shortage)} шт.</p><p>{plan.policy}</p><Allocations rows={plan.allocations}/><p className="fat-muted">Расчёт не уменьшает запас. При проведении сервер повторно проверит остатки и подберёт годные партии по FEFO.</p></section>}
  {frozen&&<div role="status" className="fat-notice"><p>Запрос по номеру {frozen.reference} уже отправлялся. Сервер мог провести отпуск. Номер и параметры зафиксированы; повтор проверит эту же операцию и не спишет товар второй раз.</p><a className="fat-link" href={'/supply/issues?reference='+encodeURIComponent(frozen.reference)} target="_blank" rel="noopener noreferrer">Проверить номер в журнале</a></div>}
  {(plan?.available||frozen)&&<label className={styles.confirm}><input type="checkbox" checked={confirmed} disabled={busy||!allowed} onChange={event=>setConfirmed(event.target.checked)}/>Подтверждаю фактическую передачу {number(frozen?.quantity??Number(draft.quantity))} шт. со склада и проведение уменьшения физического остатка и годных партий по FEFO.</label>}
  {error&&<ErrorState error={error}/>}<Button type="submit" disabled={busy||!allowed||!confirmed||!frozen&&(!valid||!plan?.available||draft.purpose.trim().length<3||draft.reference.trim().length<3)}>{busy?'Проводим отпуск…':frozen?'Проверить и повторить тот же отпуск':'Провести отпуск со склада'}</Button>
 </form>;
}
