'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {ChevronLeft,ChevronRight,Columns3} from 'lucide-react';
import {api} from '../../lib/api';
import {calendarDays,dayDate,shiftDate,shiftMonth,taskDate,taskInstant,TASK_TIMEZONE} from '../../lib/taskCalendar';
import {Badge,Button,EmptyState,EntityHeader,ErrorState,Skeleton} from '../../ui';
import {SearchInput} from '../../ui/SearchInput';
import styles from './TaskCalendar.module.css';
type Task={id:string;title:string;due_at:string|null;status:string;status_name:string;priority:string;role_name:string;assignee_name:string|null;product:{code:string;name:string}|null};
type Queue={items:Task[];total:number;more:boolean};
const DAYS=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];
const fullDate=(day:string)=>dayDate(day).toLocaleDateString('ru-RU',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'UTC'});
export function TaskCalendar(){
 const [now,setNow]=useState(()=>Date.now());
 useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),60000);return()=>clearInterval(timer)},[]);
 const today=taskDate(new Date(now));
 const [selected,setSelected]=useState(today),[anchor,setAnchor]=useState(today),[mode,setMode]=useState<'month'|'week'>('month'),[scope,setScope]=useState('team'),[search,setSearch]=useState(''),[limit,setLimit]=useState(1000);
 const query=useQuery({queryKey:['tasks-v2','calendar',scope,limit],queryFn:({signal})=>api<Queue>(`/v2/tasks?scope=${scope}&limit=${limit}`,'GET',undefined,{signal})});
 const header=<EntityHeader title="Календарь" description="Открытые задачи по срокам · московское время (UTC+3)" menu={<><Link className="fat-link" href="/tasks"><Columns3 size={16} aria-hidden="true"/>Доска задач</Link><Link className="fat-link" href="/settings/calendar">Рабочий график</Link></>}/>;
 const move=(step:number)=>{const next=mode==='month'?shiftMonth(anchor,step):shiftDate(anchor,step*7);setAnchor(next);setSelected(next);};
 const words=search.toLocaleLowerCase('ru').split(/\s+/).filter(Boolean);
 const tasks=(query.data?.items??[]).filter(task=>words.every(word=>(task.title+' '+task.role_name+' '+(task.assignee_name??'')+' '+(task.product?.code??'')+' '+(task.product?.name??'')).toLocaleLowerCase('ru').includes(word)));
 const grouped=new Map<string,Task[]>(),undated=tasks.filter(task=>task.due_at===null);
 for(const task of tasks){if(task.due_at===null)continue;const day=taskDate(task.due_at),items=grouped.get(day);if(items)items.push(task);else grouped.set(day,[task]);}
 const days=calendarDays(anchor,mode),agenda=grouped.get(selected)??[];
 const month=dayDate(anchor).toLocaleDateString('ru-RU',{month:'long',year:'numeric',timeZone:'UTC'});
 const range=mode==='month'?month:`${dayDate(days[0]).toLocaleDateString('ru-RU',{day:'numeric',month:'short',timeZone:'UTC'})} — ${dayDate(days[6]).toLocaleDateString('ru-RU',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'})}`;
 return <div className={styles.workspace}>{header}<div data-ui="filters" className={styles.filters}><div className={styles.segment} role="group" aria-label="Чьи задачи">{[['mine','Мои задачи'],['team','Задачи команды']].map(([value,label])=><button key={value} className="fat-control" aria-pressed={scope===value} onClick={()=>setScope(value)}>{label}</button>)}</div><SearchInput type="search" label="Поиск в календаре" value={search} onValueChange={setSearch} placeholder="Задача, товар или исполнитель"/><span className={styles.count}>Найдено: {tasks.length}{query.data?.more?' из загруженных':''}</span></div>
 {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
 {query.data.more&&<div data-ui="notice" data-tone="warning">Загружено {query.data.items.length} из {query.data.total} задач. Другие сроки могут не отображаться. {limit<10000?<Button variant="secondary" disabled={query.isFetching} onClick={()=>setLimit(Math.min(10000,limit+2000))}>Загрузить ещё</Button>:<Link className="fat-link" href="/tasks">Открыть полный список</Link>}</div>}
 <div className={styles.layout}><section className={styles.calendar} data-ui="panel" aria-label="Задачи по датам"><div className={styles.toolbar}><div className={styles.period}><Button variant="secondary" aria-label="Предыдущий период" onClick={()=>move(-1)}><ChevronLeft size={16}/></Button><h2 aria-live="polite">{range}</h2><ContextHelp help={{id:'tasks.deadline'}}/><Button variant="secondary" aria-label="Следующий период" onClick={()=>move(1)}><ChevronRight size={16}/></Button><Button variant="secondary" onClick={()=>{setAnchor(today);setSelected(today)}}>Сегодня</Button></div><div className={styles.segment} role="group" aria-label="Период календаря">{[['month','Месяц'],['week','Неделя']].map(([value,label])=><button key={value} className="fat-control" aria-pressed={mode===value} onClick={()=>{setAnchor(selected);setMode(value as 'month'|'week')}}>{label}</button>)}</div></div>
 <div className={styles.grid} data-mode={mode}><div className={styles.weekdays}>{DAYS.map(day=><span key={day}>{day}</span>)}</div><div className={styles.cells}>{days.map(day=>{const items=grouped.get(day)??[];return <button type="button" className={styles.day} key={day} aria-label={`${fullDate(day)}, задач: ${items.length}`} aria-pressed={selected===day} data-outside={mode==='month'&&day.slice(0,7)!==anchor.slice(0,7)} data-today={day===today} onClick={()=>setSelected(day)}><span className={styles.dayHead}><b>{Number(day.slice(8))}</b>{items.length>0&&<small>{items.length}</small>}</span><span className={styles.previews}>{items.slice(0,3).map(task=><span className={styles.preview} data-overdue={task.due_at!==null&&taskInstant(task.due_at).getTime()<now} data-status={task.status} key={task.id}>{task.title}</span>)}{items.length>3&&<span className={styles.more}>Ещё {items.length-3}</span>}</span></button>})}</div></div><p className={styles.hint}>Красным — прошедшие сроки.</p></section>
 <aside className={styles.agenda} data-ui="panel" aria-label="Задачи выбранного дня"><header><div><span className={styles.eyebrow}>Выбранный день</span><h2>{dayDate(selected).toLocaleDateString('ru-RU',{day:'numeric',month:'long',timeZone:'UTC'})}</h2><span className={styles.count}>{dayDate(selected).toLocaleDateString('ru-RU',{weekday:'long',timeZone:'UTC'})} · {agenda.length} задач</span></div>{selected===today&&<Badge>Сегодня</Badge>}</header>
 {agenda.length?<ul className={styles.list}>{agenda.map(task=><li key={task.id}><CalendarTask task={task} now={now}/></li>)}</ul>:<EmptyState title={search?'Задач по запросу нет':'Нет открытых задач'} description={search?'Очистите поиск или выберите другой день.':'На этот день задач со сроком нет. Выберите дату в календаре.'} action={search?<Button variant="secondary" onClick={()=>setSearch('')}>Очистить поиск</Button>:undefined}/>}
 <p className={styles.hint}>Чтобы перенести срок, откройте задачу и выберите «Перенести срок».</p></aside></div>{undated.length>0&&<section className={styles.agenda} data-ui="panel" aria-label="Задачи без срока"><header><h2>Без срока</h2><span className={styles.count}>{undated.length} задач</span></header><ul className={styles.list}>{undated.map(task=><li key={task.id}><CalendarTask task={task} now={now}/></li>)}</ul></section>}</>}
 </div>;
}

import {ContextHelp} from '../../ui/ContextHelp';

function CalendarTask({task,now}:{task:Task;now:number}){return <Link className={styles.task} href={'/tasks/'+task.id}><span className={styles.taskHead}><Badge tone={task.status==='waiting'?'warning':'neutral'}>{task.status_name}</Badge>{task.due_at===null?<span>Без срока</span>:<time dateTime={task.due_at} data-overdue={task.due_at!==null&&taskInstant(task.due_at).getTime()<now}>{taskInstant(task.due_at).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit',timeZone:TASK_TIMEZONE})}</time>}</span><strong>{task.title}</strong><span className={styles.owner}>{task.assignee_name??task.role_name}</span>{task.product&&<small>{task.product.code} · {task.product.name}</small>}</Link>;}
