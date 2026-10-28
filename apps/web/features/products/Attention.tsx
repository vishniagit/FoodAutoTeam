'use client';
import Link from 'next/link';
import {useState,type ReactNode} from 'react';
import {useSearchParams} from 'next/navigation';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,Dialog,ErrorState} from '../../ui';
import {useSession} from '../workspace/AppShell';
import {ProductTaskDialog} from './ProductTask';
import own from './ProductRegistry.module.css';
import type {Product} from './types';
import {useConfirm} from '../../ui/Confirm';
type Kinds={total:number;kinds:{key:string;label:string;tone:string;count:number}[]};
// Registry views by open problem: products that rule tasks are about right now.
export function ProblemChips({status,problem,onChange,controls}:{status:string;problem:string;onChange:(value:string)=>void;controls?:ReactNode}){
 const query=useQuery({queryKey:['products-attention',status],queryFn:()=>api<Kinds>('/v2/products/attention?status='+status)});
 if(!query.data?.total&&!problem&&!controls)return null;
 const d=query.data??{total:0,kinds:[]};
 const selected=d.kinds.find(k=>k.key===problem);
 return <div className={own.problemTabs} role="group" aria-label="Проблемы товаров">
  <button className="fat-control" aria-pressed={!problem} onClick={()=>onChange('')}>Все товары</button>
  <button className="fat-control" aria-pressed={problem==='any'} onClick={()=>onChange('any')}>Требуют внимания <span>{d.total}</span></button>
  <details className={own.filterMenu} key={problem}><summary className={own.filterTrigger} data-active={!!problem&&problem!=='any'}>{selected?selected.label:'Все фильтры'}{' '}{selected&&<span>{selected.count}</span>}<span aria-hidden="true">⌄</span></summary>
   <div className={own.filterPanel}>{controls&&<div className={own.filterFields}>{controls}</div>}<strong>Проблемы товара</strong>{d.kinds.map(k=><button className="fat-control" key={k.key} aria-pressed={problem===k.key} onClick={event=>{event.currentTarget.closest('details')?.removeAttribute('open');onChange(k.key);}}>{k.label}{' '}<span>{k.count}</span></button>)}
    {problem==='data'&&<Link className="fat-link" href="/products/fill">Заполнить с подсказками →</Link>}{problem==='cost'&&<Link className="fat-link" href="/products/costs">Ввести себестоимость →</Link>}
   </div>
  </details>
 </div>;}

export function ProblemBadges({product}:{product:Product}){
 // Cost is missing for most products until it is entered: a view of its own, not a badge on every row.
 const shown=(product.attention??[]).filter(a=>a.key!=='cost');if(!shown.length)return null;
 return <span style={{display:'flex',flexWrap:'wrap',gap:4}}>{shown.map(a=><span key={a.key} title={a.detail}><Badge tone={a.tone}>{a.label}{a.count>1&&a.key!=='data'?' · '+a.count:''}</Badge></span>)}</span>;}
// The registry as filtered on screen, all pages, as CSV for Excel.
export function ExportLink({q,status,problem,period}:{q:string;status:string;problem:string;period:string}){
 return <a className="fat-link" download href={'/api/v2/products/export?status='+status+'&q='+encodeURIComponent(q)+(problem?'&problem='+problem:'')+period}>Выгрузить в CSV</a>;}
// Products ticked in the registry: one task each.
export function PickedBar({ids,clear}:{ids:string[];clear:()=>void}){
 if(!ids.length)return null;
 return <div className="fat-row" style={{position:'sticky',top:8,zIndex:5,padding:'10px 14px',background:'var(--fat-panel)',border:'1px solid var(--fat-primary)',borderRadius:12,marginBottom:12}}>
  <strong style={{marginRight:'auto'}}>Выбрано товаров: {ids.length}</strong><ProductTaskDialog ids={ids} label="Поставить задачу" onDone={clear}/><CategoryDialog ids={ids} onDone={clear}/><ArchiveButton ids={ids} onDone={clear}/><Button variant="secondary" onClick={clear}>Снять выбор</Button></div>;}

const goods=(n:number)=>n%10===1&&n%100!==11?'товар':n%10>=2&&n%10<=4&&(n%100<12||n%100>14)?'товара':'товаров';
// One category or brand for the ticked products; empty fields stay as they are.
function CategoryDialog({ids,onDone}:{ids:string[];onDone:()=>void}){const user=useSession(),client=useQueryClient();const [open,setOpen]=useState(false);
 const [category,setCategory]=useState(''),[brand,setBrand]=useState('');
 const known=useQuery({queryKey:['products-fill'],queryFn:()=>api<{categories:string[];brands:string[]}>('/v2/products/fill'),enabled:open});
 const save=useMutation({mutationFn:()=>api<{changed:number}>('/v2/products/fill','POST',{sku_ids:ids,category,brand}),
  onSuccess:()=>{for(const key of ['products','products-attention','products-fill','product'])void client.invalidateQueries({queryKey:[key]});setCategory('');setBrand('');setOpen(false);onDone();}});
 if(!user.permissions.includes('catalog.write'))return null;
 return <><Button variant="secondary" onClick={()=>setOpen(true)}>Категория и бренд</Button><Dialog open={open} onOpenChange={setOpen} title={`Категория и бренд: ${ids.length} ${goods(ids.length)}`} description="Пустое поле не меняется">
  <form onSubmit={e=>{e.preventDefault();save.mutate();}}>
   <datalist id="bulk-categories">{known.data?.categories.map(c=><option key={c} value={c}/>)}</datalist><datalist id="bulk-brands">{known.data?.brands.map(b=><option key={b} value={b}/>)}</datalist>
   <label>Категория<input list="bulk-categories" value={category} maxLength={100} placeholder="не менять" onChange={e=>setCategory(e.target.value)}/></label>
   <label>Бренд<input list="bulk-brands" value={brand} maxLength={120} placeholder="не менять" onChange={e=>setBrand(e.target.value)}/></label>
   {save.error&&<ErrorState error={save.error}/>}
   <Button type="submit" disabled={save.isPending||(!category.trim()&&!brand.trim())}>Изменить у {ids.length} {ids.length%10===1&&ids.length%100!==11?'товара':'товаров'}</Button></form></Dialog></>;}

// Ticked products into the archive, or back as drafts (a draft is put to work through approval).
function ArchiveButton({ids,onDone}:{ids:string[];onDone:()=>void}){
 const confirm=useConfirm();const user=useSession(),client=useQueryClient(),params=useSearchParams();
 const restore=params.get('status')==='archived';
 const save=useMutation({mutationFn:()=>api<{changed:number}>('/v2/products/archive','POST',{sku_ids:ids,restore}),
  onSuccess:()=>{for(const key of ['products','products-attention','products-fill','products-costs','product'])void client.invalidateQueries({queryKey:[key]});onDone();}});
 if(!user.permissions.includes('catalog.write'))return null;
 const ask=restore?`Вернуть ${ids.length} ${goods(ids.length)} из архива? ${ids.length===1?'Он станет черновиком':'Они станут черновиками'}; в работу черновик переводят через согласование.`:`Убрать ${ids.length} ${goods(ids.length)} в архив? ${ids.length===1?'Он пропадёт':'Они пропадут'} из реестра «В работе». Задачи правил по ним отменятся, повторяющиеся — остановятся; поставленные вручную останутся. Вернуть можно из статуса «Архив».`;
 return <>{save.error&&<ErrorState error={save.error}/>}<Button variant="secondary" disabled={save.isPending} onClick={async()=>{if(await confirm(ask))save.mutate();}}>{restore?'Вернуть из архива':'В архив'}</Button></>;}
