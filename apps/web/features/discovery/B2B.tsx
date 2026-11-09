'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams,useRouter} from 'next/navigation';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {EntityHeader,Button,Badge,Skeleton,ErrorState,EmptyState,Select,DateInput} from '../../ui';
import {GuardedForm,GuardedDialog} from '../../ui/FormGuard';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import styles from './Research.module.css';
type Track={id:string;deal_id:string;sku_id:string;dossier_id:string|null;stage:string;due_on:string;next_step:string;version:number;deal:string;deal_stage:string;product:string;customer:string;can_write:boolean};
type Data={items:Track[];total:number;can_write:boolean;stages:{key:string;label:string}[]};
type Evidence={id:string;action:string;source_ref:string;note:string;created_at:string;snapshot:{stage:string;next_step:string;due_on:string;version:string}};

export function B2B(){
 const params=useSearchParams(),router=useRouter(),client=useQueryClient(),[offset,setOffset]=useState(0),[create,setCreate]=useState(false),[edit,setEdit]=useState<Track|null>(null);
 const track=params.get('track'),sku=params.get('sku');
 const query=useQuery({queryKey:['b2b',track,sku,offset],queryFn:()=>api<Data>('/v2/b2b?'+new URLSearchParams({...(track?{track}:{}),...(sku?{sku}:{}),offset:String(offset)}))});
 const refresh=()=>{void client.invalidateQueries({queryKey:['b2b']});void client.invalidateQueries({queryKey:['lifecycle']});void client.invalidateQueries({queryKey:['b2b-evidence']})};
 return <div className={styles.workspace}><EntityHeader title="Запуски B2B" description="Образцы, условия, листинг и заказы клиента с основанием каждого этапа" action={query.data?.can_write?<Button onClick={()=>setCreate(true)}>Связать товар со сделкой</Button>:undefined} menu={<><Link className="fat-button fat-button-ghost" href="/sales/b2b/orders">Заказы и оплаты B2B</Link><Link className="fat-button fat-button-ghost" href="/sales/clients">Клиенты и сделки</Link><Link className="fat-button fat-button-ghost" href="/operations?rule=b2b">Контроль сроков</Link></>}/>
  {(track||sku)&&<p className={styles.muted}>{track?'Показан один запуск':'Запуски одного товара'} · <Link className="fat-link" href="/sales/b2b">все запуски</Link></p>}
  {query.isPending?<Skeleton/>:query.error&&!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
   {query.isError&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
   {query.data.items.length?<div className={styles.rows}>{query.data.items.map(row=><article className={styles.row} key={row.id}><div className={styles.heading}><div><h2>{row.product}</h2><p>{row.customer} · {row.deal}</p></div><Badge tone={row.stage==='complete'?'success':'neutral'}>{query.data.stages.find(s=>s.key===row.stage)?.label}</Badge></div><ol className={styles.steps} aria-label="Этапы B2B">{query.data.stages.map(s=><li key={s.key} aria-current={row.stage===s.key?'step':undefined}>{s.label}</li>)}</ol><p><strong>Следующий шаг:</strong> {row.next_step}</p><p className={styles.muted}>Срок: {row.due_on}</p>{row.deal_stage==='lost'&&<p className={styles.notice}>Сделка проиграна. Верните её в работу в CRM, чтобы продолжить запуск.</p>}<div className={styles.actions}>{row.can_write&&row.deal_stage!=='lost'&&<Button variant="secondary" onClick={()=>setEdit(row)}>Зафиксировать результат</Button>}<Link className="fat-link" href={'/sales/clients?deal='+row.deal_id}>Открыть сделку</Link>{row.dossier_id&&<Link className="fat-link" href={'/products/development?dossier='+row.dossier_id}>Досье продукта</Link>}</div><TrackHistory id={row.id} stages={query.data.stages}/></article>)}</div>:<EmptyState title="Товары ещё не связаны со сделками" description="Создайте клиента и сделку, затем выберите товар и ближайший шаг по запуску. По каждому этапу сохраняется основание: письмо, протокол дегустации, условия или номер заказа."/>}
   {!track&&query.data.total>25&&<div className={styles.actions}><Button variant="secondary" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-25))}>Назад</Button><span>Страница {offset/25+1} · всего {query.data.total}</span><Button variant="secondary" disabled={offset+25>=query.data.total} onClick={()=>setOffset(n=>n+25)}>Далее</Button></div>}
  </>}
  <GuardedDialog open={create||!!edit} onOpenChange={v=>{if(!v){setCreate(false);setEdit(null)}}} title={edit?'Результат этапа B2B':'Товар в сделке B2B'}>{(create||edit)&&<TrackForm key={edit?.id??'new'} row={edit} dossier={params.get('dossier')} done={id=>{setCreate(false);setEdit(null);refresh();router.push('/sales/b2b?track='+id)}}/>}</GuardedDialog>
 </div>;
}

function TrackHistory({id,stages}:{id:string;stages:Data['stages']}){
 const [open,setOpen]=useState(false),[offset,setOffset]=useState(0);
 const query=useQuery({queryKey:['b2b-evidence',id,offset],queryFn:()=>api<{items:Evidence[];has_more:boolean}>('/v2/b2b/'+id+'/evidence?offset='+offset),enabled:open});
 return <details onToggle={e=>setOpen(e.currentTarget.open)}><summary>История и основания</summary>{query.isPending&&open?<Skeleton/>:query.error?<ErrorState error={query.error}/>:query.data&&<><ul>{query.data.items.map(e=><li key={e.id}><strong>{new Date(e.created_at).toLocaleString('ru-RU')} · {stages.find(s=>s.key===e.snapshot.stage)?.label}</strong><p>{e.source_ref} {e.note}</p><p className={styles.muted}>Следующий шаг: {e.snapshot.next_step} · до {e.snapshot.due_on}</p></li>)}</ul><div className={styles.actions}><Button variant="ghost" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-25))}>Более новые</Button><Button variant="ghost" disabled={!query.data.has_more} onClick={()=>setOffset(n=>n+25)}>Более ранние</Button></div></>}</details>;
}

function TrackForm({row,dossier,done}:{row:Track|null;dossier:string|null;done:(id:string)=>void}){
 const [deal,setDeal]=useState(''),[dealTitle,setDealTitle]=useState(''),[product,setProduct]=useState<CatalogValue|null>(null),[valid,setValid]=useState(false),[q,setQ]=useState(''),[search,setSearch]=useState(''),[offset,setOffset]=useState(0);
 const [v,setV]=useState({action:row?.stage==='complete'?'reschedule':'advance',due_on:row?.due_on??'',next_step:row?.next_step??'',source_ref:'',note:''}); const identity=useRequestIdentity();
 const options=useQuery({queryKey:['b2b-deal-options',search,offset],queryFn:()=>api<{items:{id:string;title:string}[];has_more:boolean}>('/v2/b2b/deal-options?'+new URLSearchParams({q:search,offset:String(offset)})),enabled:!row});
 const save=useMutation({mutationFn:()=>{const body=row?{version:row.version,...v}:{deal_id:deal,sku_id:product?.id,dossier_id:dossier,due_on:v.due_on,next_step:v.next_step};return api<{id:string}>(row?'/v2/b2b/'+row.id+'/decisions':'/v2/b2b','POST',identity(body,'request_key'))},onSuccess:r=>done(r.id)});
 const update=(field:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[field]:e.target.value});
 return <GuardedForm draft={{deal,product,v}} busy={save.isPending} error={save.error} reviewHref="/sales/b2b" unsafeCreate={!row} className={styles.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync()}}>
  {!row&&<><label>Поиск сделки<input value={q} maxLength={120} onChange={e=>setQ(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();setSearch(q.trim());setOffset(0)}}}/></label><Button type="button" variant="secondary" onClick={()=>{setSearch(q.trim());setOffset(0)}}>Найти сделку</Button>{options.error&&<ErrorState error={options.error}/>}<Select label="Сделка" required value={deal} onChange={e=>{setDeal(e.target.value);setDealTitle(options.data?.items.find(o=>o.id===e.target.value)?.title??'')}}><option value="">Выберите сделку</option>{deal&&!options.data?.items.some(o=>o.id===deal)&&<option value={deal}>{dealTitle}</option>}{options.data?.items.map(o=><option key={o.id} value={o.id}>{o.title}</option>)}</Select>{deal&&<p className={styles.muted}>Выбрана: {dealTitle}. Поиск другой страницы сохраняет выбранную связь.</p>}<div className={styles.actions}><Button type="button" variant="ghost" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-10))}>Предыдущие сделки</Button><Button type="button" variant="ghost" disabled={!options.data?.has_more} onClick={()=>setOffset(n=>n+10)}>Следующие сделки</Button></div><CatalogField label="Товар" value={product} onChange={setProduct} onValidityChange={setValid}/></>}
  {row&&<><p>{row.product} · {row.customer}</p><Select label="Решение" value={v.action} onChange={update('action')}><option value="reschedule">Уточнить следующий шаг и срок</option>{row.stage!=='complete'&&<option value="advance">Текущий этап подтверждён — продолжить</option>}</Select><label>Основание результата<input value={v.source_ref} onChange={update('source_ref')} minLength={3} maxLength={500} required placeholder="Например: протокол дегустации № 12"/></label><label>Что подтверждено<textarea value={v.note} onChange={update('note')} minLength={3} maxLength={2000} required rows={3}/></label></>}
  <label>Следующий шаг<textarea value={v.next_step} onChange={update('next_step')} minLength={3} maxLength={500} required rows={2}/></label><DateInput label="Срок следующего шага" type="date" value={v.due_on} onChange={update('due_on')} required/>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||(!row&&(!deal||!product||!valid))}>Сохранить результат</Button>
 </GuardedForm>;
}
