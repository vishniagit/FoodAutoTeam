'use client';
import {useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {api} from '../../lib/api';
import {Button,ErrorState,Skeleton,DateInput} from '../../ui';
import styles from './Tasks.module.css';
import own from './TaskTime.module.css';
import {HelpHeading,HelpField} from '../../ui/ContextHelp';
type Entry={id:string;version:number;worked_on:string;minutes:number;note:string;who:string;mine:boolean;final:boolean;can_void:boolean};
type Time={items:Entry[];total:number;final:boolean;scope:'all'|'own';today:string;from:string;can_add:boolean;task_version:number;task_done:boolean};
/** Minutes in words: 75 → «1 ч 15 мин». */
export function hm(m:number){const h=Math.floor(m/60),r=m%60;return h?`${h} ч${r?` ${r} мин`:''}`:`${r} мин`;}
/** Hours and minutes typed by a person, as minutes; null when nothing sensible was typed. */
export function typed(hours:string,mins:string){const h=Number((hours||'0').replace(',','.')),m=Number(mins||'0');
 if(!Number.isFinite(h)||!Number.isFinite(m)||h<0||m<0)return null;const total=Math.round(h*60+m);return total>0&&total<=1440?total:null;}
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long'});
/** Time spent on a task: what was recorded and by whom, and a quick way to add one's own. */
export function TaskTime({id}:{id:string}){const client=useQueryClient();const [open,setOpen]=useState<Time|null>(null);const [drop,setDrop]=useState<Entry|null>(null);
 const query=useQuery({queryKey:['task-time',id],queryFn:()=>api<Time>('/v2/tasks/'+id+'/time')});
 const done=()=>{setOpen(null);setDrop(null);void client.invalidateQueries({queryKey:['task-time',id]});void client.invalidateQueries({queryKey:['team-time']});};
 if(query.isPending)return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'tasks-task-time.c80d7e81'}}>Время</HelpHeading><Skeleton/></section>;
 if(!query.data)return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'tasks-task-time.c80d7e81'}}>Время</HelpHeading><ErrorState error={query.error} retry={()=>void query.refetch()}/></section>;
 const d=query.data;
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'tasks-task-time.c80d7e81'}}>Время</HelpHeading>{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {d.items.length?<p>{d.scope==='own'?'Вы потратили':'Потрачено'} <b>{hm(d.total)}</b>{d.final?' — это всё время по задаче':''}.</p>
   :<p className="fat-muted">{d.scope==='own'?'Вы ещё не записали время по этой задаче.':'Время по задаче ещё не записано.'} Запись помогает увидеть, на что уходят часы команды.</p>}
  {d.items.length>0&&<ul className="fat-list">{d.items.map(e=><li key={e.id}><span>{hm(e.minutes)} · {e.note}</span>
   <small className={styles.meta}><span>{day(e.worked_on)}</span>{d.scope==='all'&&<span>{e.who}</span>}{e.final&&<span>итог по задаче</span>}
    {e.can_void&&<button type="button" className="fat-link" onClick={()=>setDrop(e)}>Убрать</button>}</small></li>)}</ul>}
  {d.can_add&&!d.final&&<Button variant="secondary" onClick={()=>setOpen(d)}>Записать время</Button>}
  <Dialog open={!!open} onOpenChange={value=>{if(!value)setOpen(null)}} title="Записать время">{open&&<AddTime id={id} d={open} done={done}/>}</Dialog>
  <Dialog open={!!drop} onOpenChange={o=>{if(!o)setDrop(null);}} title="Убрать запись времени">{drop&&<DropTime e={drop} done={done}/>}</Dialog>
 </section>;}
function AddTime({id,d,done}:{id:string;d:Time;done:()=>void}){const [v,setV]=useState({h:'',m:'',on:d.today,note:'',final:false});const identity=useRequestIdentity(),operations=useRequestIdentity();
 const total=typed(v.h,v.m);
 const request=()=>identity(operations({task_id:id,task_version:d.task_version,worked_on:v.on,minutes:String(total),source_note:v.note.trim(),final_for_task:v.final},'operation_key'));
 const frozen=useRef<ReturnType<typeof request>|null>(null),retrying=useRef(false);
 const save=useMutation({mutationFn:()=>{const payload=frozen.current??request();frozen.current=payload;return api('/effort/measurements','POST',payload)},onSuccess:done,onError:error=>{const status=(error as {status?:number}).status;if(status&&status<500&&status!==408)frozen.current=null}});
 const status=(save.error as {status?:number}|null)?.status,uncertain=!!save.error&&(!status||status===408||status>=500);
 const retry=async()=>{if(retrying.current)return;retrying.current=true;try{await save.mutateAsync()}catch{/* Keep frozen request for the next replay. */}finally{retrying.current=false}};
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} uncertainResult={uncertain} reviewHref={'/tasks/'+id} className={own.form} onSubmit={e=>{e.preventDefault();if(!uncertain&&total!==null&&v.note.trim().length>=3)return save.mutateAsync();}}><fieldset disabled={uncertain} style={{border:0,padding:0,minWidth:0}}>
  <div className={own.pair}><HelpField help={{id:'tasks.time-entry'}}>Часов<input inputMode="decimal" value={v.h} onChange={e=>setV({...v,h:e.target.value})} placeholder="0"/></HelpField>
   <HelpField help={{id:'tasks.time-entry'}}>Минут<input type="number" min={0} max={59} value={v.m} onChange={e=>setV({...v,m:e.target.value})} placeholder="0"/></HelpField></div>
  <DateInput label="Когда" min={d.from} max={d.today} value={v.on} onChange={e=>setV({...v,on:e.target.value})} required/>
  <label>Что делали<input value={v.note} onChange={e=>setV({...v,note:e.target.value})} required minLength={3} maxLength={2000} placeholder="Например: сверил этикетки с документами"/></label>
  {d.task_done&&<HelpField help={{id:'tasks.last-time'}} className={own.check}><input type="checkbox" checked={v.final} onChange={e=>setV({...v,final:e.target.checked})}/>Это последняя запись — больше времени на задачу не уйдёт</HelpField>}
  {(v.h||v.m)&&total===null&&<p className="fat-negative">Укажите от 1 минуты до 24 часов.</p>}
  {save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={total===null||v.note.trim().length<3||save.isPending}>Сохранить</Button></fieldset>{uncertain&&<div role="status"><p>Сервер мог сохранить время. Правки заблокированы; повтор отправляет тот же запрос и ключ.</p><Button type="button" onClick={()=>void retry()}>Повторить запись времени</Button></div>}</GuardedForm>;}
function DropTime({e,done}:{e:Entry;done:()=>void}){const [reason,setReason]=useState('');
 const save=useMutation({mutationFn:()=>api('/effort/measurements/'+e.id+'/void','POST',{version:e.version,reason:reason.trim()}),onSuccess:done});
 return <GuardedForm draft={{reason}} busy={save.isPending} error={save.error} className={own.form} onSubmit={x=>{x.preventDefault();if(reason.trim().length>=3)return save.mutateAsync();}}><p>{hm(e.minutes)} · {e.note}</p>
  <label>Почему убираете<input value={reason} onChange={x=>setReason(x.target.value)} required minLength={3} maxLength={2000} placeholder="Например: записал не на ту задачу"/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={reason.trim().length<3||save.isPending}>Убрать</Button></GuardedForm>;}
