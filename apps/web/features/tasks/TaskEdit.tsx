'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState} from '../../ui';
import styles from './Tasks.module.css';
type Person={id:string;name:string;is_self:boolean};
export type Editable={id:string;version:number;due_on:string;can_reschedule:boolean;assignee_id:string|null;assignees:Person[]};
const shift=(days:number)=>{const d=new Date();d.setDate(d.getDate()+days);return d.toLocaleDateString('sv-SE');};
/** Due date and assignee, changed on the task page. */
export function TaskEdit({task,manager,roleName}:{task:Editable;manager:boolean;roleName:string}){
 const client=useQueryClient();const [due,setDue]=useState(task.due_on<shift(0)?shift(0):task.due_on);
 const done=()=>{void client.invalidateQueries({queryKey:['task']});void client.invalidateQueries({queryKey:['tasks-v2']});void client.invalidateQueries({queryKey:['day']});};
 const move=useMutation({mutationFn:(due_on:string)=>api('/v2/tasks/'+task.id+'/due','PUT',{due_on,version:task.version}),onSettled:done});
 const give=useMutation({mutationFn:(employee_id:string|null)=>api('/tasks/'+task.id+'/assignment','PUT',{employee_id,version:task.version}),onSettled:done});
 const self=task.assignees.find(p=>p.is_self);
 const canGive=manager?task.assignees.length>0||!!task.assignee_id:!!self&&!task.assignee_id;
 const nobody=manager&&task.can_reschedule&&!canGive;
 if(!task.can_reschedule&&!canGive)return null;
 const busy=move.isPending||give.isPending;
 return <div className={styles.edit}>
  {task.can_reschedule&&<form className={styles.editRow} onSubmit={e=>{e.preventDefault();if(due&&due!==task.due_on)move.mutate(due);}}>
   <label>Перенести срок<input type="date" value={due} min={shift(0)} max={shift(365)} onChange={e=>setDue(e.target.value)}/></label>
   <Button type="submit" variant="secondary" disabled={busy||!due||due===task.due_on}>Перенести</Button>
   {[[1,'Завтра'],[3,'Через 3 дня'],[7,'Через неделю']].map(([days,label])=><Button key={label} type="button" variant="secondary" className={styles.quick} disabled={busy||shift(days as number)===task.due_on} onClick={()=>{setDue(shift(days as number));move.mutate(shift(days as number));}}>{label}</Button>)}
  </form>}
  {canGive&&(manager?<div className={styles.editRow}><label>Исполнитель<select value={task.assignee_id??''} disabled={busy} onChange={e=>give.mutate(e.target.value||null)}>
    <option value="">Без исполнителя — любой с этой ролью</option>{task.assignees.map(p=><option key={p.id} value={p.id}>{p.name}{p.is_self?' (вы)':''}</option>)}</select></label>
</div>
   :<div className={styles.editRow}><Button variant="secondary" disabled={busy} onClick={()=>give.mutate(self!.id)}>Взять на себя</Button></div>)}
  {nobody&&<p className="fat-muted">Назначить исполнителя некому: в команде нет сотрудников с ролью «{roleName}». <Link className="fat-link" href="/team/people">Добавить в команду</Link></p>}
  {(move.error||give.error)&&<ErrorState error={move.error??give.error}/>}
 </div>;}
