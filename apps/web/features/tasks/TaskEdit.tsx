'use client';
import {useRef,useState} from 'react';
import Link from 'next/link';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {taskDate,shiftDate} from '../../lib/taskCalendar';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {Button,ErrorState,Select,DateInput} from '../../ui';
import styles from './Tasks.module.css';
type Person={id:string;name:string;is_self:boolean};
export type Editable={id:string;version:number;due_on:string|null;can_reschedule:boolean;assignee_id:string|null;assignees:Person[]};
/** Deadlines use Moscow dates; an open editor retains the observed task version. */
export function TaskEdit({task,manager,roleName,writable}:{task:Editable;manager:boolean;roleName:string;writable:boolean}){
 const client=useQueryClient(),lock=useRef(false);const [edit,setEdit]=useState<Editable|null>(null);
 const done=()=>{for(const key of ['task','tasks-v2','day'])void client.invalidateQueries({queryKey:[key]})};
 const give=useMutation({mutationFn:(employee_id:string|null)=>api('/tasks/'+task.id+'/assignment','PUT',{employee_id,version:task.version}),onSettled:done});
 const assign=async(id:string|null)=>{if(!writable||lock.current)return;lock.current=true;try{await give.mutateAsync(id)}catch{/* The server error remains visible. */}finally{lock.current=false}};
 const self=task.assignees.find(p=>p.is_self),canGive=writable&&(manager?task.assignees.length>0||!!task.assignee_id:!!self&&!task.assignee_id);
 return <div className={styles.edit}>
  {writable&&task.can_reschedule&&<Button variant="secondary" disabled={give.isPending} onClick={()=>setEdit(task)}>Перенести срок</Button>}
  {canGive&&(manager?<div className={styles.editRow}><Select label="Исполнитель" value={task.assignee_id??''} disabled={give.isPending||!!edit} onChange={e=>void assign(e.target.value||null)}><option value="">Без исполнителя — любой с этой ролью</option>{task.assignees.map(p=><option key={p.id} value={p.id}>{p.name}{p.is_self?' (вы)':''}</option>)}</Select></div>
   :<Button variant="secondary" disabled={give.isPending||!!edit} onClick={()=>void assign(self!.id)}>Взять на себя</Button>)}
  {manager&&task.can_reschedule&&!canGive&&<p className="fat-muted">Назначить исполнителя некому: в команде нет сотрудников с ролью «{roleName}». <Link className="fat-link" href="/team/people">Добавить в команду</Link></p>}
  {give.error&&<ErrorState error={give.error}/>}
  <GuardedDialog open={!!edit} onOpenChange={open=>{if(!open)setEdit(null)}} title="Перенести срок задачи">{edit&&<Deadline task={edit} available={writable&&task.can_reschedule} done={()=>{setEdit(null);done()}}/>}</GuardedDialog>
 </div>;
}
function Deadline({task,available,done}:{task:Editable;available:boolean;done:()=>void}){
 const today=taskDate(new Date()),[due,setDue]=useState(task.due_on===null||task.due_on<today?today:task.due_on);
 const move=useMutation({mutationFn:()=>api('/v2/tasks/'+task.id+'/due','PUT',{due_on:due,version:task.version}),onSuccess:done});
 const valid=due>=today&&due<=shiftDate(today,365)&&due!==task.due_on;
 return <GuardedForm draft={{due}} busy={move.isPending} error={move.error} reviewHref={'/tasks/'+task.id} className={styles.edit} onSubmit={e=>{e.preventDefault();if(valid&&available)return move.mutateAsync()}}>
  <p className="fat-muted">Дата по московскому времени (UTC+3). После выбора подтвердите перенос.</p>
  <DateInput label="Новый срок" value={due} min={today} max={shiftDate(today,365)} disabled={!available} onChange={e=>setDue(e.target.value)}/>
  <div className="fat-row">{[[1,'Завтра'],[3,'Через 3 дня'],[7,'Через неделю']].map(([days,label])=><Button key={label} type="button" variant="secondary" disabled={!available} onClick={()=>setDue(shiftDate(today,Number(days)))}>{label}</Button>)}</div>
  {!available&&<p role="status">Перенос больше недоступен. Проверьте актуальную задачу.</p>}{move.error&&<ErrorState error={move.error}/>}<Button type="submit" disabled={!available||!valid}>Подтвердить перенос</Button>
 </GuardedForm>;
}
