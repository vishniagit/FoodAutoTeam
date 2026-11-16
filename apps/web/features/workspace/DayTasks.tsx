'use client';
import {useState} from 'react';
import Link from 'next/link';
import {AlarmClock,ArrowUpRight,CheckCheck,Plus,Zap,CalendarDays} from 'lucide-react';
import {Badge,CollapsiblePanel,ExpandableList,ErrorState,Button,Skeleton} from '../../ui';
import {isTaskOverdue,taskDeadline,undatedLast} from '../../lib/taskDeadline';
import {SearchInput} from '../../ui/SearchInput';
import styles from './DayTasks.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {useModuleVisibility} from './ModuleVisibility';
export type DayTask={id:string;title:string;due_at:string|null;status:string;source:string};
export function DayTasks({title,items,storageKey,canCreate=false,signals=false}:{title:string;items:DayTask[];storageKey:string;canCreate?:boolean;signals?:boolean}){
 const [urgentOnly,setUrgentOnly]=useState(false),[search,setSearch]=useState('');
 const end=new Date(),now=end.getTime();end.setHours(23,59,59,999);
 const urgent=items.filter(t=>t.due_at!==null&&Date.parse(t.due_at)<=end.getTime());
 const words=search.toLocaleLowerCase('ru').split(/\s+/).filter(Boolean);
 const shown=(urgentOnly?urgent:items).filter(task=>words.every(word=>task.title.toLocaleLowerCase('ru').includes(word))).sort(undatedLast);
 return <CollapsiblePanel help={{id:'workspace-day-tasks.block'}} title={title} count={items.length} storageKey={storageKey}>
  {items.length>0&&<div className={styles.controls}><div className={styles.search}><SearchInput label={'Поиск: '+title} value={search} onValueChange={setSearch} placeholder="Найти задачу…"/></div><div className={styles.filters} role="group" aria-label={'Показать: '+title}><button className="fat-control" aria-pressed={!urgentOnly} onClick={()=>setUrgentOnly(false)}>Все · {items.length}</button><button className="fat-control" aria-pressed={urgentOnly} onClick={()=>setUrgentOnly(true)}><AlarmClock size={14} aria-hidden="true"/>До конца дня · {urgent.length}</button></div></div>}
  {shown.length?<ExpandableList className={styles.list}>{shown.map(t=><li key={t.id} data-overdue={isTaskOverdue(t.due_at,now)}><Link href={'/tasks/'+t.id} className={styles.task}><span className={styles.taskIcon}>{signals?<Zap size={17} aria-hidden="true"/>:<ArrowUpRight size={17} aria-hidden="true"/>}</span><span className={styles.body}><strong>{t.title}</strong><small className={styles.due} data-overdue={isTaskOverdue(t.due_at,now)}><CalendarDays size={12} aria-hidden="true"/>{taskDeadline(t.due_at)}</small><Badge tone={t.status==='waiting'?'warning':'neutral'}>{t.status==='in_progress'?'В работе':t.status==='waiting'?'На согласовании':'Открыта'}</Badge></span></Link></li>)}</ExpandableList>:<div className={styles.empty}><span className={styles.emptyIcon}><CheckCheck size={23} aria-hidden="true"/></span><strong>{search?'Ничего не найдено':urgentOnly&&items.length?'Срочных задач нет':signals?'Сигналов сейчас нет':'Очередь свободна'}</strong><p>{search?'Попробуйте другое название или очистите поиск.':urgentOnly&&items.length?'Откройте остальные задачи, чтобы спланировать работу заранее.':signals?'Здесь появятся задачи, когда автоматические правила обнаружат отклонения.':canCreate?'Добавьте следующий шаг для себя или команды — со сроком и ответственным.':'Новых задач для вас сейчас нет. Посмотрите общую очередь, чтобы спланировать работу.'}</p>{search&&<Button variant="secondary" onClick={()=>setSearch('')}>Очистить поиск</Button>}{urgentOnly&&items.length>0&&<Button variant="secondary" onClick={()=>setUrgentOnly(false)}>Показать остальные задачи</Button>}</div>}
  <div className={styles.footer}><Link className="fat-button fat-button-secondary" href={signals?"/tasks?scope=team&view=open":"/tasks?scope=mine&view=open"}>Открыть доску задач <ArrowUpRight size={15} aria-hidden="true"/></Link>{canCreate&&!signals&&<Link className="fat-button fat-button-secondary" href="/tasks?create=1"><Plus size={15} aria-hidden="true"/>Создать задачу</Link>}</div>
 </CollapsiblePanel>;
}

/** The home queue is always the authenticated person's five nearest tasks. */
export function NearestTasks({items,total,pending,error,retry,canCreate,teamMissing=false,unassigned}:{items:DayTask[];total?:number;pending:boolean;error:Error|null;retry:()=>void;canCreate:boolean;teamMissing?:boolean;unassigned?:number}){
 const {visible}=useModuleVisibility();
 return <section className={styles.nearest} aria-labelledby="today-tasks" data-ui="today-tasks" data-help-anchor><div className={styles.nearestHead}><HelpHeading as="h2" help={{id:'workspace-day-tasks.a47c14c1'}} id="today-tasks">Мои задачи{total!==undefined&&<span> · {total}</span>}</HelpHeading><Link className="fat-link" href="/tasks?scope=mine">Все задачи</Link></div>
  {pending?<Skeleton lines={3} label="Загружаем ваши задачи"/>:error?<ErrorState error={error} retry={retry}/>:items.length?<ul className={styles.nearestList}>{[...items].sort(undatedLast).slice(0,5).map(task=><li key={task.id}><Link href={'/tasks/'+task.id}><span>{task.title}</span><time dateTime={task.due_at??undefined}>{taskDeadline(task.due_at)}</time><ArrowUpRight size={16} aria-hidden="true"/></Link></li>)}</ul>:teamMissing?<div className={styles.nearestEmpty}><p>Задачи не назначены: добавьте команду.{unassigned?` Без исполнителя: ${unassigned}.`:''}</p>{visible('/team/people')&&<Link className="fat-link" href="/team/people?setup=1">Настроить команду и роли</Link>}</div>:<div className={styles.nearestEmpty}><CheckCheck size={20} aria-hidden="true"/><p>У вас нет назначенных открытых задач.</p>{canCreate&&<Link className="fat-link" href="/tasks?scope=mine&create=1">Создать задачу</Link>}</div>}
 </section>;
}
