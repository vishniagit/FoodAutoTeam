'use client';
import {AdaptiveTable} from './AdaptiveTable';
import {useEffect,useRef,useState,type ReactNode} from 'react';
import {flushSync} from 'react-dom';
import './TaskWorkspaceStructure.css';
import {Dialog} from './Dialog';
import {api} from '../lib/api';
import {date,roleNames,type User} from '../lib/types';
import {Select} from '../ui';

export type TaskItem={id:string;title:string;role:string;status:string;priority:string;source:string;due_at:string;version:number;assignee_id:string|null;assignee_name:string|null;can_update:boolean;object_ref:string;type_code:string|null;checklist:unknown[];sla_snapshot:Record<string,unknown>};
type TaskPage={items:TaskItem[];next_cursor:string|null;has_more:boolean;limit:number;as_of:string;consistency:string;cursor_signed:boolean};
type Props={user:User;revision:number;renderTask:(task:TaskItem,onTransfer?:()=>void)=>ReactNode};
const statuses:Record<string,string>={all:'Все задачи',open:'К выполнению',in_progress:'В работе',waiting:'В ожидании',done:'Завершены',cancelled:'Отменены'};
export function PagedTasksWorkspace(props:Props){
 const [session,setSession]=useState({user:props.user,revision:props.revision,key:0});
 if(session.user!==props.user||session.revision!==props.revision)setSession({user:props.user,revision:props.revision,key:session.key+1});
 return <TaskFilters key={session.key} {...props}/>;
}
function TaskFilters({user,renderTask}:Props){
 const [layout,setLayout]=useState<'list'|'board'>('list');
 const [status,setStatus]=useState('all'),[role,setRole]=useState('all'),[q,setQ]=useState(''),[source,setSource]=useState(''),[search,setSearch]=useState({q:'',source:''}),[restart,setRestart]=useState(0);
 if(!user.permissions.includes('tasks.read'))return <section className="panel"><p>Нет доступа к списку задач.</p></section>;
 const roles=user.roles.some(value=>['head','admin','viewer'].includes(value))?Object.keys(roleNames):user.roles.filter(value=>roleNames[value]);
 const params=new URLSearchParams({limit:'25'});
 if(status!=='all')params.set('status',status);
 if(role!=='all')params.set('role',role);
 if(search.q)params.set('q',search.q);
 if(search.source)params.set('source',search.source);
 const query='/tasks-page?'+params.toString();
 return <section className="tasks-records" aria-label="Список задач"><div className="task-view-switch" role="group" aria-label="Представление задач"><button className="fat-control" type="button" aria-pressed={layout==='list'} onClick={()=>setLayout('list')}>Список</button><button className="fat-control" type="button" aria-pressed={layout==='board'} onClick={()=>setLayout('board')}>Доска</button><span>Все доступные задачи · фильтры по данным</span></div><form className="toolbar" onSubmit={event=>{event.preventDefault();setSearch({q:q.trim(),source:source.trim()});}}><Select label="Статус задачи" value={status} onChange={event=>setStatus(event.target.value)}>{Object.entries(statuses).map(([value,title])=><option key={value} value={value}>{title}</option>)}</Select><Select label="Роль задачи" value={role} onChange={event=>setRole(event.target.value)}><option value="all">Все доступные роли</option>{roles.map(value=><option key={value} value={value}>{roleNames[value]}</option>)}</Select><label>Найти задачу<input placeholder="Название задачи" maxLength={120} value={q} onChange={event=>setQ(event.target.value)}/></label><details className="task-advanced-filters"><summary>Источник задачи</summary><label>Источник (точный код)<input placeholder="Например, manual" maxLength={100} pattern="[A-Za-z0-9_.:\-]+" value={source} onChange={event=>setSource(event.target.value)}/></label></details><button type="submit" className="fat-button fat-button-primary primary">Применить поиск</button><button type="button" className="fat-button fat-button-ghost text-button" onClick={()=>{setQ('');setSource('');setSearch({q:'',source:''});setStatus('all');setRole('all');setRestart(value=>value+1);}}>Сбросить фильтры</button></form><TaskPages key={`${query}:${restart}`} query={query} layout={layout} renderTask={renderTask} restart={()=>setRestart(value=>value+1)}/></section>;
}
function TaskPages({query,layout,renderTask,restart}:{query:string;layout:'list'|'board';renderTask:Props['renderTask'];restart:()=>void}){
 const [selected,setSelected]=useState<TaskItem|null>(null);
 const [page,setPage]=useState<TaskPage|null>(null),[initialError,setInitialError]=useState(''),[moreError,setMoreError]=useState(''),[loadingMore,setLoadingMore]=useState(false);
 const alive=useRef(false),morePending=useRef(false);
 useEffect(()=>{alive.current=true;let active=true;api<TaskPage>(query).then(value=>{if(active)setPage(value);}).catch(error=>{if(active)setInitialError(error instanceof Error?error.message:'Ошибка загрузки');});return()=>{active=false;alive.current=false;};},[query]);
 async function more(){if(!page?.next_cursor||morePending.current)return;morePending.current=true;setLoadingMore(true);setMoreError('');try{const next=await api<TaskPage>(query+'&cursor='+encodeURIComponent(page.next_cursor));if(alive.current)setPage(previous=>previous?{...next,items:Array.from(new Map([...previous.items,...next.items].map(task=>[task.id,task])).values())}:next);}catch(error){if(alive.current)setMoreError(error instanceof Error?error.message:'Ошибка загрузки');}finally{if(alive.current){morePending.current=false;setLoadingMore(false);}}}
 if(initialError)return <div className="panel"><p className="error" role="alert">Не удалось загрузить задачи: {initialError}</p><button className="fat-button fat-button-secondary secondary" onClick={restart}>Повторить загрузку</button></div>;
 if(!page)return <p role="status">Загрузка задач…</p>;
 return <><p className="panel-note">Загружено задач: {page.items.length}. Начало списка: {date(page.as_of)}. Статусы могут измениться во время просмотра; список не является историческим снимком.</p>{page.items.length===0&&layout==='list'?<p className="empty">По выбранным фильтрам задач нет.</p>:layout==='list'?<div className="table-scroll"><AdaptiveTable className="task-list-table"><thead><tr><th>Задача</th><th>Статус</th><th>Исполнитель / роль</th><th>Срок</th><th>Приоритет</th></tr></thead><tbody>{page.items.map(task=><tr key={task.id}><td><button className="fat-record-option task-row-title" onClick={()=>setSelected(task)}>{task.title}</button></td><td><span className="tag gray">{statuses[task.status]||task.status}</span></td><td>{task.assignee_name||roleNames[task.role]||task.role}</td><td><time>{date(task.due_at)}</time></td><td><span className={task.priority==='high'?'tag orange':'tag gray'}>{task.priority==='high'?'Высокий':'Обычный'}</span></td></tr>)}</tbody></AdaptiveTable></div>:<div className="kanban">{Object.entries(statuses).filter(([status])=>status!=='all'&&(status!=='cancelled'||page.items.some(task=>task.status===status))).map(([status,title])=><section key={status} className="kanban-column"><h2>{title}<span>{page.items.filter(task=>task.status===status).length}</span></h2>{!page.items.some(task=>task.status===status)&&<p className="column-empty">Нет задач</p>}{page.items.filter(task=>task.status===status).map(task=><div key={task.id}>{renderTask(task)}</div>)}</section>)}</div>}{moreError&&<p className="error" role="alert">Не удалось загрузить следующую страницу: {moreError}. Можно повторить запрос или начать список заново.</p>}{page.has_more&&page.next_cursor&&<button className="fat-button fat-button-secondary secondary" disabled={loadingMore} onClick={more}>{loadingMore?'Загрузка следующей страницы…':'Загрузить ещё'}</button>}<button className="fat-button fat-button-secondary secondary" onClick={restart}>Начать список заново</button>{selected&&<Dialog title="Карточка задачи" onClose={()=>setSelected(null)}><dl className="task-record-summary"><div><dt>Статус</dt><dd>{statuses[selected.status]||selected.status}</dd></div><div><dt>Исполнитель / роль</dt><dd>{selected.assignee_name||roleNames[selected.role]||selected.role}</dd></div><div><dt>Срок</dt><dd>{date(selected.due_at)}</dd></div><div><dt>Версия записи</dt><dd>{selected.version}</dd></div></dl>{renderTask(selected,()=>flushSync(()=>setSelected(null)))}</Dialog>}</>;
}
