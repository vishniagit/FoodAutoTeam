'use client';
import {useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {Button,Dialog,ErrorState} from '../../ui';
import {useSession} from '../workspace/AppShell';
const tasks=(n:number)=>n%10===1&&n%100!==11?'задачу':n%10>=2&&n%10<=4&&(n%100<12||n%100>14)?'задачи':'задач';
// A task about one or several products: any role for product people, one's own role otherwise.
export function ProductTaskDialog({ids,label,onDone}:{ids:string[];label:string;onDone?:()=>void}){const user=useSession(),client=useQueryClient();const [open,setOpen]=useState(false);
 const roles=Object.entries(roleNames).filter(([role])=>user.roles.some(r=>r==='head'||r==='admin')||user.permissions.includes('catalog.write')||user.roles.includes(role));
 const [title,setTitle]=useState(''),[role,setRole]=useState((roles.find(([key])=>key!=='head'&&key!=='admin')??roles[0])?.[0]??''),[days,setDays]=useState(2),[priority,setPriority]=useState('normal');
 const save=useMutation({mutationFn:()=>{const body={title,role,due_days:days,priority};return ids.length===1?api('/v2/products/'+ids[0]+'/tasks','POST',body):api('/v2/products/tasks','POST',{...body,sku_ids:ids});},
  onSuccess:()=>{for(const id of ids)void client.invalidateQueries({queryKey:['product-tasks',id]});void client.invalidateQueries({queryKey:['tasks-v2']});setTitle('');setOpen(false);onDone?.();}});
 if(!user.permissions.includes('tasks.write'))return null;
 return <><Button variant="secondary" onClick={()=>setOpen(true)}>{label}</Button><Dialog open={open} onOpenChange={setOpen} title={ids.length===1?'Задача по товару':`Задача по ${ids.length} товарам`} description={ids.length>1?'Каждому товару — своя задача':undefined}>
  {ids.length>1&&<p className="fat-muted">Каждому из {ids.length} товаров — своя задача с этим названием: её видно в карточке товара и в очереди.</p>}
  <form onSubmit={e=>{e.preventDefault();save.mutate();}}><label>Что сделать<input value={title} onChange={e=>setTitle(e.target.value)} required minLength={3} maxLength={200} placeholder="Например: обновить фото упаковки"/></label>
   <label>Кому<select value={role} onChange={e=>setRole(e.target.value)}>{roles.map(([key,name])=><option key={key} value={key}>{name}</option>)}</select></label>
   <label>Срок, дней<input type="number" min={1} max={365} value={days} onChange={e=>setDays(Number(e.target.value))}/></label>
   <label>Приоритет<select value={priority} onChange={e=>setPriority(e.target.value)}><option value="normal">Обычный</option><option value="high">Высокий</option></select></label>
   {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||title.trim().length<3}>{ids.length===1?'Поставить':`Поставить ${ids.length} ${tasks(ids.length)}`}</Button></form></Dialog></>;}
