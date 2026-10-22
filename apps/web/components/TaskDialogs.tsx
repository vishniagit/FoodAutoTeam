"use client";
import {useId,useLayoutEffect,useRef,useState,type ReactNode} from 'react';
import {Dialog} from './Dialog';
import {api} from '../lib/api';
import {roleNames,type User} from '../lib/types';
import {PagedEmployeePicker,type EmployeeSelection} from './PagedEmployeePicker';
import styles from './TaskDialogs.module.css';
import {useFormGuard} from '../ui/FormGuard';
import {Select} from '../ui';
import Link from 'next/link';

type Common={user:User;online:boolean;onClose:()=>void;onSaved:()=>void};
export type AssignmentTask={id:string;title:string;role:string;version:number;assignee_id:string|null};
const scope=(user:User)=>JSON.stringify([user.roles,user.permissions]);
function Frame({title,busy,onClose,children}:{title:string;busy:boolean;onClose:()=>void;children:ReactNode}){
 return <Dialog title={title} busy={busy} onClose={onClose} closeLabel="Закрыть" className={styles.dialog}>{children}</Dialog>;
}
function useGuard(user:User){
 const alive=useRef(false),pending=useRef(false),basis=scope(user);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 return {isPending:()=>pending.current,begin:()=>{pending.current=true;},finish:()=>{pending.current=false;},current:()=>alive.current&&scope(user)===basis&&user.permissions.includes('tasks.write')};
}
export function CreateTaskDialog(props:Common&{initialRole:string}){
 const [identity,setIdentity]=useState({user:props.user,generation:0});if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <CreateSession key={identity.generation+'|'+scope(props.user)} {...props}/>;
}
function CreateSession({user,online,initialRole,onClose,onSaved}:Common&{initialRole:string}){
 const available=Object.keys(roleNames).filter(role=>user.roles.includes(role)||user.roles.some(value=>['head','admin'].includes(value)));
 const [role,setRole]=useState(available.includes(initialRole)?initialRole:available[0]??''),[title,setTitle]=useState(''),[priority,setPriority]=useState('normal'),[days,setDays]=useState('2'),[employee,setEmployee]=useState<EmployeeSelection|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [uncertain,setUncertain]=useState(false);
 const checkClose=useFormGuard({role,title,priority,days,employee},busy,false,uncertain);
 const formId=useId(),guard=useGuard(user),allowed=user.permissions.includes('tasks.write');
 async function save(){
  if(!online||!allowed||uncertain||guard.isPending()||!guard.current())return;
  if(title.trim().length<3||title.trim().length>200||!available.includes(role)||!/^\d{1,3}$/.test(days)||Number(days)<1||Number(days)>365){setError('Укажите название, доступную роль и срок от 1 до 365 дней.');return;}
  guard.begin();setBusy(true);setError('');
  try{await api('/tasks','POST',{title:title.trim(),role,priority,due_days:Number(days),assignee_id:employee?.id??null});if(guard.current())onSaved();}catch(error){if(guard.current()){setError(error instanceof Error?error.message:'Не удалось создать задачу');const status=(error as {status?:number})?.status;if(!status||status===408||status>=500)setUncertain(true);}}finally{if(guard.current()){guard.finish();setBusy(false);}}
 }
 return <Frame title="Создать задачу" busy={busy} onClose={()=>{if(checkClose())onClose()}}>{user.permissions.includes('finance.write')&&<p><Link className="fat-button fat-button-secondary" href="/finance/expenses?quick=1" onClick={onClose}>Добавить расход</Link></p>}<form id={formId} className={styles.fields} onSubmit={event=>{event.preventDefault();void save();}}>
 <fieldset className={styles.fieldGroup}><legend>Содержание задачи</legend><label>Что нужно сделать<input required minLength={3} maxLength={200} value={title} disabled={busy} onChange={event=>setTitle(event.target.value)} placeholder="Например, проверить новую поставку"/></label></fieldset><fieldset className={styles.fieldGroup}><legend>Ответственность</legend>
 <Select label="Ответственная роль" value={role} disabled={busy} onChange={event=>{setRole(event.target.value);setEmployee(null);}}>{available.map(value=><option key={value} value={value}>{roleNames[value]}</option>)}</Select></fieldset><fieldset className={styles.fieldGroup}><legend>Приоритет и срок</legend>
 <div className="form-row"><Select label="Приоритет" value={priority} disabled={busy} onChange={event=>setPriority(event.target.value)}><option value="normal">Обычный</option><option value="high">Высокий</option></Select><label>Срок, дней<input type="number" min={1} max={365} required value={days} disabled={busy} onChange={event=>setDays(event.target.value)}/></label></div></fieldset></form>
 {user.permissions.includes('team.read')&&<PagedEmployeePicker user={user} role={role} value={employee} onChange={setEmployee} label="Исполнитель новой задачи" scopeKey="create-task" disabled={busy||!online||!allowed}/>}
 {!employee&&<p>Задача попадёт в очередь роли. Исполнитель не выбран.</p>}{error&&<p className="error" role="alert">{error}</p>}{uncertain&&<p role="status">Ответ сервера потерян. Повторная отправка остановлена: <a className="fat-link" href="/tasks?view=open" target="_blank" rel="noopener noreferrer">проверьте список задач</a> перед новым созданием.</p>}<button className="fat-button fat-button-primary primary" form={formId} type="submit" disabled={busy||uncertain||!online||!allowed||!role}>Создать задачу</button></Frame>;
}
export function AssignmentDialog(props:Common&{task:AssignmentTask}){
 const [identity,setIdentity]=useState({user:props.user,generation:0});if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <AssignmentSession key={identity.generation+'|'+scope(props.user)+'|'+props.task.id+'|'+props.task.version} {...props}/>;
}
function AssignmentSession({user,task,online,onClose,onSaved}:Common&{task:AssignmentTask}){
 const [employee,setEmployee]=useState<EmployeeSelection|null>(task.assignee_id?{id:task.assignee_id}:null),[busy,setBusy]=useState(false),[error,setError]=useState('');const guard=useGuard(user);
 const checkClose=useFormGuard({employee},busy);
 const allowed=user.permissions.includes('tasks.write')&&user.permissions.includes('team.read'),changed=(employee?.id??null)!==task.assignee_id,canClear=user.permissions.includes('team.write');
 async function save(){if(!online||!allowed||!changed||(!employee&&!canClear)||guard.isPending()||!guard.current())return;guard.begin();setBusy(true);setError('');try{await api('/tasks/'+encodeURIComponent(task.id)+'/assignment','PUT',{version:task.version,employee_id:employee?.id??null});if(guard.current())onSaved();}catch(error){if(guard.current())setError(error instanceof Error?error.message:'Не удалось обновить исполнителя');}finally{if(guard.current()){guard.finish();setBusy(false);}}}
 return <Frame title="Назначение исполнителя" busy={busy} onClose={()=>{if(checkClose())onClose()}}><p>{task.title}</p><p>Версия задачи: {task.version}. При конфликте закройте окно и обновите задачи.</p><PagedEmployeePicker user={user} role={task.role} value={employee} onChange={setEmployee} label="Исполнитель задачи" scopeKey={task.id+':'+task.version} disabled={busy||!online||!allowed}/>{!employee&&<p>{canClear?'Выбрана очередь роли.':'Выберите свой профиль для назначения на себя.'}</p>}{error&&<p className="error" role="alert">{error}</p>}<button className="fat-button fat-button-primary primary" type="button" disabled={busy||!online||!allowed||!changed||(!employee&&!canClear)} onClick={()=>void save()}>Сохранить исполнителя</button></Frame>;
}
