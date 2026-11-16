'use client';
import {taskDeadline,undatedLast} from '../lib/taskDeadline';
import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {Dialog} from './Dialog';
import {date,roleNames,type User} from '../lib/types';
import {PagedEmployeePicker,type EmployeeSelection} from './PagedEmployeePicker';
import {Select,Button,Skeleton} from '../ui';
import {HelpHeading} from '../ui/ContextHelp';
const scopeOf=(user:User)=>JSON.stringify([user.roles,user.permissions]);
type Props={user:User;notify:(message:string)=>void;onChange:()=>Promise<void>|void};
type Entry={key:string;label:string;done?:boolean};
type Spec={code:string;title:string;role:string;calendar_sla_minutes:number;checklist:Entry[];autoclose_criterion:string;automatic_resolution_supported:boolean;source_block:string};
type Task={id:string;title:string;type_code:string;role:string;status:string;version:number;due_at:string|null;sla_snapshot:{basis?:string;work_minutes?:number};checklist:Entry[];can_update:boolean;assignee_name:string|null};
const statuses:Record<string,string>={open:'К выполнению',in_progress:'В работе',waiting:'Ожидает решения',done:'Завершена',cancelled:'Отменена'};
export function TaskTypesWorkspace(props:Props){
 const [identity,setIdentity]=useState({user:props.user,generation:0});
 if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <Session key={identity.generation+'|'+scopeOf(props.user)} {...props}/>;
}
function Session({user,notify,onChange}:Props){
 const scope=scopeOf(user),alive=useRef(false),pending=useRef(false),generation=useRef(0),loadSequence=useRef(0);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const current=useCallback(()=>alive.current&&scopeOf(user)===scope&&user.permissions.includes('tasks.read'),[user,scope]);
 const [business,setBusiness]=useState(false);
 const [specs,setSpecs]=useState<Spec[]>([]),[tasks,setTasks]=useState<Task[]>([]),[error,setError]=useState(''),[loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[selected,setSelected]=useState<Spec|null>(null),[search,setSearch]=useState(''),[role,setRole]=useState(''),[title,setTitle]=useState(''),[assignee,setAssignee]=useState<EmployeeSelection|null>(null),[minutes,setMinutes]=useState(1440);
 const writable=user.permissions.includes('tasks.write'),manager=user.roles.some(r=>['head','admin'].includes(r));
 const load=useCallback(async()=>{if(!current())return false;const ticket=++loadSequence.current;const [catalogue,rows]=await Promise.all([api<{rows:Spec[]}>('/task-types'),api<Task[]>('/task-types/tasks')]);if(!current()||ticket!==loadSequence.current)return false;setSpecs(catalogue.rows);setTasks(rows);return true;},[current]);
 useEffect(()=>{let active=true;void load().catch(e=>{if(active&&current())setError(e instanceof Error?e.message:'Не удалось загрузить');}).finally(()=>{if(active&&current())setLoading(false);});return()=>{active=false;};},[load,current]);
 async function perform(action:()=>Promise<unknown>,message:string,editorGeneration=generation.current){if(pending.current||!current()||!user.permissions.includes('tasks.write'))return false;pending.current=true;setBusy(true);setError('');const valid=()=>current()&&generation.current===editorGeneration;try{await action();if(!valid())return false;if(!await load()||!valid())return false;await onChange();if(valid())notify(message);return valid();}catch(e){if(valid())setError(e instanceof Error?e.message:'Не удалось сохранить');return false;}finally{pending.current=false;if(current())setBusy(false);}}
 function close(){generation.current++;setSelected(null);}
 function open(spec:Spec){if(!current()||!user.permissions.includes('tasks.write')||(!manager&&!user.roles.includes(spec.role)))return;generation.current++;setSelected(spec);setTitle(spec.title);setMinutes(spec.calendar_sla_minutes);setAssignee(null);setBusiness(false);}
 function toggle(task:Task,key:string){const done=task.checklist.filter(item=>item.done).map(item=>item.key);const next=done.includes(key)?done.filter(value=>value!==key):[...done,key];void perform(()=>api('/task-types/tasks/'+task.id+'/checklist','PUT',{version:task.version,done_keys:next}),'Чек-лист сохранён');}
 const filtered=specs.filter(spec=>(!role||spec.role===role)&&(!search||[spec.title,spec.code].some(value=>value.toLocaleLowerCase().includes(search.toLocaleLowerCase()))));
 return <div className="task-types-workspace">
  <p className="task-types-note">Типовые ручные задачи с календарным или рабочим сроком и чек-листами. Сроки требуют проверки командой. BPMN-карта ещё не передана; ссылки на её шаги появятся после сверки.</p>
  {error&&<div className="error" role="alert">{error}</div>}
  {loading?<Skeleton label="Загрузка каталога" lines={2}/>:<>
   <div className="task-types-toolbar"><label>Поиск типа<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Название или код"/></label><Select label="Роль" value={role} onChange={e=>setRole(e.target.value)}><option value="">Все доступные</option>{[...new Set(specs.map(s=>s.role))].map(value=><option key={value} value={value}>{roleNames[value]||value}</option>)}</Select></div>
   <div className="task-types-catalogue">{filtered.map(spec=><section className="panel task-type-card" key={spec.code}><div className="panel-heading"><h2>{spec.title}</h2></div><code>{spec.code}</code><p>{roleNames[spec.role]} · {spec.calendar_sla_minutes/1440} календ. дн.</p><ul>{spec.checklist.map(entry=><li key={entry.key}>{entry.label}</li>)}</ul><p className="task-types-criterion">Критерий устранения: {spec.autoclose_criterion}</p><small>{spec.automatic_resolution_supported?'Автозакрытие поддержано в связанном доменном процессе.':'Автозакрытие этого типа ещё не подключено.'} Ручная копия завершается отдельно. Исходный блок {spec.source_block}.</small>{writable&&<Button variant="secondary" className="secondary" disabled={busy} onClick={()=>open(spec)}>Создать по шаблону</Button>}</section>)}</div>
   {!filtered.length&&<div className="empty">Подходящих типов нет</div>}
   <section className="panel task-types-created" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'task-types-workspace.27c077f6'}}>Задачи по шаблонам</HelpHeading><span>{tasks.length}</span></div><p className="task-types-note">Пункты можно отмечать по мере выполнения. Чек-лист не меняет статус задачи; завершите её в разделе «Задачи».</p>{[...tasks].sort(undatedLast).map(task=><article className="task-checklist" key={task.id}><div><h3>{task.title}</h3><p>{statuses[task.status]||task.status} · {roleNames[task.role]} · {task.assignee_name||'Очередь роли'} · {task.due_at===null?'Без срока':'до '+taskDeadline(task.due_at,date)}</p><code>{task.type_code} · версия {task.version}</code>{task.sla_snapshot.basis&&<small>Рабочий срок: {task.sla_snapshot.work_minutes} мин. · сохранён снимок календаря</small>}</div><div>{task.checklist.map(entry=><label key={entry.key}><input type="checkbox" checked={!!entry.done} disabled={busy||!writable||!task.can_update||['done','cancelled'].includes(task.status)} onChange={()=>toggle(task,entry.key)}/>{entry.label}</label>)}</div></article>)}{!tasks.length&&<div className="empty">Создайте первую задачу по шаблону</div>}</section>
  </>}
  {selected&&<Dialog title="Создать задачу по шаблону" onClose={close}><p>{roleNames[selected.role]} · ручное завершение</p><form id="task-template-create" onSubmit={async e=>{e.preventDefault();const ok=await perform(()=>api('/task-types/'+selected.code+'/create','POST',{title,assignee_id:assignee?.id??null,...(business?{business_minutes:minutes}:{due_minutes:minutes})}),'Типовая задача создана');if(ok)close();}}><label>Название<input required minLength={3} maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/></label><label><input type="checkbox" checked={business} onChange={e=>{setBusiness(e.target.checked);setMinutes(e.target.checked?480:selected.calendar_sla_minutes);}}/>Рассчитать по рабочему календарю</label><label>{business?'Срок, рабочие минуты':'Срок от создания, календарные минуты'}<input type="number" required min={1} max={business?100000:525600} value={minutes} onChange={e=>setMinutes(Number(e.target.value))}/></label></form><PagedEmployeePicker user={user} role={selected.role} value={assignee} onChange={setAssignee} label="Исполнитель типовой задачи" scopeKey={selected.code} disabled={busy}/><p className="task-types-note">Без выбранного исполнителя задача остаётся в очереди роли.</p><p className="task-types-note">Создаётся новая ручная задача. Повторная отправка формы создаст отдельную задачу.</p><div className="modal-actions"><Button type="button" variant="secondary" className="secondary" onClick={close}>Отмена</Button><Button form="task-template-create" type="submit" variant="primary" className="primary" disabled={busy||title.trim().length<3}>{busy?'Создание…':'Создать задачу'}</Button></div></Dialog>}
 </div>;
}
