'use client';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {ListToolbar} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {timestamp} from '../../lib/format';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select} from '../../ui';
import {useSession} from '../workspace/AppShell';
import styles from './Recurring.module.css';
type Every='day'|'week'|'month';
type Schedule={id:string;title:string;role:string;role_name:string;priority:'normal'|'high';every:Every;weekday:number|null;monthday:number|null;due_days:number;active:boolean;
 next_on:string|null;described:string;version:number;steps:string[];product:{id:string;name:string}|null;open_task:{id:string;status:string;due_at:string}|null};
type Body={title:string;role:string;priority:'normal'|'high';every:Every;weekday:number|null;monthday:number|null;due_days:number;sku_id:string|null;active:boolean;steps:string[]};
const WEEKDAYS=['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'];
const day=(iso:string)=>new Date(iso+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long',weekday:'short'});
/** Tasks that repeat: the worker sets the next one on the scheduled day. */
export function Recurring(){const user=useSession(),client=useQueryClient();const [editing,setEditing]=useState<Schedule|'new'|null>(null),[search,setSearch]=useState(''),[view,setView]=useState('all');
 const query=useQuery({queryKey:['task-schedules'],queryFn:()=>api<{items:Schedule[];can_write:boolean}>('/v2/tasks/schedules')});
 const toggle=useMutation({mutationFn:(s:Schedule)=>api('/v2/tasks/schedules/'+s.id,'PUT',{...body(s),active:!s.active,version:s.version}),onSettled:()=>void client.invalidateQueries({queryKey:['task-schedules']})});
 const writable=!!query.data?.can_write;
 const header=<><EntityHeader title="Повторяющиеся" description="Задачи, которые нужно делать регулярно: каждый день, в день недели или раз в месяц. Московское время (UTC+3). В назначенный день задача сама появится в очереди." action={writable?<Button onClick={()=>setEditing('new')}>Новая повторяющаяся задача</Button>:undefined}/><Link className="fat-button fat-button-secondary" href="/tasks">← Все задачи</Link></>;
 const dialog=<Dialog open={!!editing} onOpenChange={open=>{if(!open)setEditing(null);}} title={editing==='new'?'Новая повторяющаяся задача':'Изменить повторяющуюся задачу'}>{editing&&<ScheduleForm key={editing==='new'?'new':editing.id} schedule={editing==='new'?null:editing} roles={Object.entries(roleNames).filter(([role])=>user.roles.some(r=>r==='admin'||r==='head')||user.roles.includes(role))} done={()=>{setEditing(null);void client.invalidateQueries({queryKey:['task-schedules']});}}/>}</Dialog>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const items=query.data.items,shown=items.filter(s=>(view==='all'||(view==='active')===s.active)&&textMatches(search,s.title,s.role_name,s.product?.name,...s.steps));
 const views=[['all','Все',items.length],['active','Работают',items.filter(s=>s.active).length],['off','Остановлены',items.filter(s=>!s.active).length]] as const;
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}<p className="fat-muted">Остановка запрещает новые запуски. Уже созданные задачи остаются в очереди и сохраняют свои сроки.</p>
  {toggle.error&&<ErrorState error={toggle.error}/>}
  <ListToolbar label="Поиск повторяющейся задачи" placeholder="Название, роль, товар или шаг" search={search} onSearch={setSearch} view={view} onView={setView} views={views} shown={shown.length} total={items.length} initialView="all" reset={()=>{setSearch('');setView('all')}}/>
  {shown.length?<ul className={styles.list}>{shown.map(s=><li key={s.id} className={styles.item} data-active={s.active}>
   <div className={styles.body}><strong>{s.priority==='high'&&<span className={styles.high} title="Высокий приоритет" aria-label="Высокий приоритет">!</span>}{s.title}</strong>
    <small className={styles.meta}><span>{s.described}</span><span>{s.role_name}</span><span>{s.due_days===0?'сделать в тот же день':s.due_days===1?'срок — следующий день':`срок — ${s.due_days} дн.`}</span>{s.steps.length>0&&<span title={s.steps.join('\n')}>шагов: {s.steps.length}</span>}{s.product&&<Link className="fat-link" href={'/products/'+s.product.id}>{s.product.name}</Link>}</small>
    <small className={styles.meta}>{s.active?(s.next_on?<span>Следующая: {day(s.next_on)}<ContextHelp help={{id:'tasks.recurrence'}}/></span>:<Badge tone="warning">Следующий запуск ещё не рассчитан</Badge>):<Badge>Остановлена</Badge>}{s.open_task&&<Link className="fat-link" href={'/tasks/'+s.open_task.id}>Открытая задача, срок {timestamp(s.open_task.due_at)}</Link>}</small></div>
   {writable&&<div className={styles.actions}><Button variant="secondary" onClick={()=>setEditing(s)}>Изменить</Button><Button variant="secondary" disabled={toggle.isPending} onClick={()=>toggle.mutate(s)}>{s.active?'Остановить':'Возобновить'}</Button></div>}
  </li>)}</ul>
  :<EmptyState title={items.length?'Повторения не найдены':'Повторяющихся задач пока нет'} action={items.length?<Button variant="secondary" onClick={()=>{setSearch('');setView('all')}}>Сбросить фильтры</Button>:writable?<Button onClick={()=>setEditing('new')}>Настроить повторение</Button>:undefined} description={items.length?'Измените поиск или снимите фильтр состояния.':'Например: каждый понедельник сверить остатки, 1-го числа проверить сроки сертификатов.'}/>}
  {dialog}
 </>;}
const body=(s:Schedule):Body=>({title:s.title,role:s.role,priority:s.priority,every:s.every,weekday:s.weekday,monthday:s.monthday,due_days:s.due_days,sku_id:s.product?.id??null,active:s.active,steps:s.steps});
function ScheduleForm({schedule,roles,done}:{schedule:Schedule|null;roles:[string,string][];done:()=>void}){
 const [v,setV]=useState<Body>(schedule?body(schedule):{title:'',role:roles[0]?.[0]??'',priority:'normal',every:'week',weekday:0,monthday:1,due_days:0,sku_id:null,active:true,steps:[]});
 const [steps,setSteps]=useState(v.steps.join('\n'));
 const [product,setProduct]=useState<CatalogValue|null>(schedule?.product??null),[productValid,setProductValid]=useState(!schedule?.product);
 const parsedSteps=steps.split('\n').map(x=>x.trim()).filter(Boolean),stepsBad=parsedSteps.length>30||parsedSteps.some(x=>x.length>200);
 const sent:Body={...v,steps:parsedSteps};
 const save=useMutation({mutationFn:()=>schedule?api('/v2/tasks/schedules/'+schedule.id,'PUT',{...sent,version:schedule.version}):api('/v2/tasks/schedules','POST',sent),onSuccess:done});
 const set=(patch:Partial<Body>)=>setV({...v,...patch});
 return <GuardedForm draft={{v,steps}} busy={save.isPending} error={save.error} reviewHref={"/tasks/recurring"} unsafeCreate={!schedule} onSubmit={e=>{e.preventDefault();if(!stepsBad&&productValid)return save.mutateAsync();}}>
  <label>Что сделать<input value={v.title} required minLength={3} maxLength={200} onChange={e=>set({title:e.target.value})}/></label>
  <Select label="Исполнитель по роли" value={v.role} onChange={e=>set({role:e.target.value})}>{roles.map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select>
  <Select help={{id:'tasks.recurrence'}} label="Повторять" value={v.every} onChange={e=>set({every:e.target.value as Every,weekday:v.weekday??0,monthday:v.monthday??1})}><option value="day">Каждый день</option><option value="week">Каждую неделю</option><option value="month">Каждый месяц</option></Select>
  {v.every==='week'&&<Select label="День недели" value={v.weekday??0} onChange={e=>set({weekday:Number(e.target.value)})}>{WEEKDAYS.map((w,i)=><option key={w} value={i}>{w}</option>)}</Select>}
  {v.every==='month'&&<Select label="Число месяца" value={v.monthday??1} onChange={e=>set({monthday:Number(e.target.value)})}>{Array.from({length:28},(_,i)=><option key={i} value={i+1}>{i+1}</option>)}</Select>}
  <Select help={{id:'tasks.deadline'}} label="Срок" value={v.due_days} onChange={e=>set({due_days:Number(e.target.value)})}>{[0,1,2,3,5,7,14].map(d=><option key={d} value={d}>{d===0?'В тот же день':d===1?'На следующий день':`Через ${d} дн.`}</option>)}</Select>
  <Select label="Приоритет" value={v.priority} onChange={e=>set({priority:e.target.value as Body['priority']})}><option value="normal">Обычный</option><option value="high">Высокий</option></Select>
  <CatalogField label="Товар, если задача о нём" value={product} onChange={p=>{setProduct(p);set({sku_id:p?.id??null})}} onValidityChange={setProductValid}/>
  <label>Шаги, по одному в строке<textarea rows={4} value={steps} placeholder={'Сверить остатки\nОтметить расхождения\nОтправить закупщику'} onChange={e=>setSteps(e.target.value)}/><small className="fat-muted">Каждая новая задача придёт с этими шагами — их отмечают на странице задачи.</small></label>
  {stepsBad&&<p role="alert">Не больше 30 шагов, каждый до 200 символов. Сократите текст — лишние шаги не обрезаются автоматически.</p>}{save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={save.isPending||!productValid||stepsBad}>{schedule?'Сохранить':'Создать'}</Button>
 </GuardedForm>;}

import {ContextHelp} from '../../ui/ContextHelp';
