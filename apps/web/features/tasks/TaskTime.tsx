'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,Dialog,ErrorState,Skeleton} from '../../ui';
import styles from './Tasks.module.css';
import own from './TaskTime.module.css';
type Entry={id:string;version:number;worked_on:string;minutes:number;note:string;who:string;mine:boolean;final:boolean;can_void:boolean};
type Time={items:Entry[];total:number;final:boolean;scope:'all'|'own';today:string;from:string;can_add:boolean;task_version:number;task_done:boolean};
/** Minutes in words: 75 → «1 ч 15 мин». */
export function hm(m:number){const h=Math.floor(m/60),r=m%60;return h?`${h} ч${r?` ${r} мин`:''}`:`${r} мин`;}
/** Hours and minutes typed by a person, as minutes; null when nothing sensible was typed. */
export function typed(hours:string,mins:string){const h=Number((hours||'0').replace(',','.')),m=Number(mins||'0');
 if(!Number.isFinite(h)||!Number.isFinite(m)||h<0||m<0)return null;const total=Math.round(h*60+m);return total>0&&total<=1440?total:null;}
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long'});
/** Time spent on a task: what was recorded and by whom, and a quick way to add one's own. */
export function TaskTime({id}:{id:string}){const client=useQueryClient();const [open,setOpen]=useState(false);const [drop,setDrop]=useState<Entry|null>(null);
 const query=useQuery({queryKey:['task-time',id],queryFn:()=>api<Time>('/v2/tasks/'+id+'/time')});
 const done=()=>{setOpen(false);setDrop(null);void client.invalidateQueries({queryKey:['task-time',id]});void client.invalidateQueries({queryKey:['team-time']});};
 if(query.isPending)return <section className="fat-panel"><h2>Время</h2><Skeleton/></section>;
 if(query.error||!query.data)return <section className="fat-panel"><h2>Время</h2><ErrorState error={query.error} retry={()=>void query.refetch()}/></section>;
 const d=query.data;
 return <section className="fat-panel"><h2>Время</h2>
  {d.items.length?<p>{d.scope==='own'?'Вы потратили':'Потрачено'} <b>{hm(d.total)}</b>{d.final?' — это всё время по задаче':''}.</p>
   :<p className="fat-muted">{d.scope==='own'?'Вы ещё не записали время по этой задаче.':'Время по задаче ещё не записано.'} Запись помогает увидеть, на что уходят часы команды.</p>}
  {d.items.length>0&&<ul className="fat-list">{d.items.map(e=><li key={e.id}><span>{hm(e.minutes)} · {e.note}</span>
   <small className={styles.meta}><span>{day(e.worked_on)}</span>{d.scope==='all'&&<span>{e.who}</span>}{e.final&&<span>итог по задаче</span>}
    {e.can_void&&<button type="button" className="fat-link" onClick={()=>setDrop(e)}>Убрать</button>}</small></li>)}</ul>}
  {d.can_add&&!d.final&&<Button variant="secondary" onClick={()=>setOpen(true)}>Записать время</Button>}
  <Dialog open={open} onOpenChange={setOpen} title="Записать время">{open&&<AddTime id={id} d={d} done={done}/>}</Dialog>
  <Dialog open={!!drop} onOpenChange={o=>{if(!o)setDrop(null);}} title="Убрать запись времени">{drop&&<DropTime e={drop} done={done}/>}</Dialog>
 </section>;}
function AddTime({id,d,done}:{id:string;d:Time;done:()=>void}){const [v,setV]=useState({h:'',m:'',on:d.today,note:'',final:false});const [keys]=useState(()=>({op:'v2-'+crypto.randomUUID(),idem:crypto.randomUUID()}));
 const total=typed(v.h,v.m);
 const save=useMutation({mutationFn:()=>api('/effort/measurements','POST',{task_id:id,task_version:d.task_version,operation_key:keys.op,idempotency_key:keys.idem,worked_on:v.on,minutes:String(total),source_note:v.note.trim(),final_for_task:v.final}),onSuccess:done});
 return <form className={own.form} onSubmit={e=>{e.preventDefault();save.mutate();}}>
  <div className={own.pair}><label>Часов<input inputMode="decimal" value={v.h} onChange={e=>setV({...v,h:e.target.value})} placeholder="0"/></label>
   <label>Минут<input type="number" min={0} max={59} value={v.m} onChange={e=>setV({...v,m:e.target.value})} placeholder="0"/></label></div>
  <label>Когда<input type="date" min={d.from} max={d.today} value={v.on} onChange={e=>setV({...v,on:e.target.value})} required/></label>
  <label>Что делали<input value={v.note} onChange={e=>setV({...v,note:e.target.value})} required minLength={3} maxLength={2000} placeholder="Например: сверил этикетки с документами"/></label>
  {d.task_done&&<label className={own.check}><input type="checkbox" checked={v.final} onChange={e=>setV({...v,final:e.target.checked})}/>Это последняя запись — больше времени на задачу не уйдёт</label>}
  {(v.h||v.m)&&total===null&&<p className="fat-negative">Укажите от 1 минуты до 24 часов.</p>}
  {save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={total===null||v.note.trim().length<3||save.isPending}>Сохранить</Button></form>;}
function DropTime({e,done}:{e:Entry;done:()=>void}){const [reason,setReason]=useState('');
 const save=useMutation({mutationFn:()=>api('/effort/measurements/'+e.id+'/void','POST',{version:e.version,reason:reason.trim()}),onSuccess:done});
 return <form className={own.form} onSubmit={x=>{x.preventDefault();save.mutate();}}><p>{hm(e.minutes)} · {e.note}</p>
  <label>Почему убираете<input value={reason} onChange={x=>setReason(x.target.value)} required minLength={3} maxLength={2000} placeholder="Например: записал не на ту задачу"/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={reason.trim().length<3||save.isPending}>Убрать</Button></form>;}
