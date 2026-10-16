'use client';
import {useRef,useState,type CSSProperties} from 'react';
import {AlarmClock,CalendarDays,CalendarRange,Clock3,LayoutGrid,List,ChevronDown,ChevronUp,ArrowUpRight,Columns3,Flag,UserRound,CheckCircle2,Plus,SlidersHorizontal,Circle,Zap,ListChecks,Package,ArrowRight} from 'lucide-react';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {useForm} from 'react-hook-form';
import {z} from 'zod';
import {zodResolver} from '@hookform/resolvers/zod';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {timestamp} from '../../lib/format';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {DiscussionThread} from '../../components/DiscussionThread';
import {useSession} from '../workspace/AppShell';
import {TaskEdit,type Editable} from './TaskEdit';
import {TaskChecklist,type Checkable} from './TaskChecklist';
import {TaskTime} from './TaskTime';
import {SearchInput} from '../../ui/SearchInput';
import styles from './Tasks.module.css';
type Bucket='overdue'|'today'|'week'|'later';
type Item={id:string;title:string;status:string;status_name:string;priority:string;role:string;role_name:string;source:string;source_name:string;automatic:boolean;
 due_at:string;created_at:string;bucket:Bucket|null;overdue_days:number;product:{id:string;name:string;code:string}|null;href:string|null;link_label:string|null;
 assignee_name:string|null;version:number;can_update:boolean;next:string|null;closed_at?:string;closed_how?:string|null;progress?:{total:number;done:number;next:string|null}};
type Count={key:string;name:string;count:number};
type Queue={items:Item[];closed:boolean;more:boolean;closed_days:number;buckets:Record<Bucket,number>;roles:Count[];sources:Count[]};
type Context={facts:{label:string;value:string}[];quote:string|null;title:string|null;lines:string[]};
type Related={id:string;title:string;source_name:string;role_name:string;bucket:Bucket|null;overdue_days:number;due_at:string;status_name:string};
type Detail=Item&Editable&Checkable&{related:Related[];object_ref:string|null;history:{at:string;from:string|null;to:string;how:string}[];context:Context|null};
const VIEWS:{key:string;label:string}[]=[{key:'overdue',label:'Просрочено'},{key:'today',label:'Сегодня'},{key:'week',label:'На неделе'},{key:'later',label:'Позже'},{key:'open',label:'Все открытые'},{key:'closed',label:'Завершённые'}];
const PAGE=50;
const STATUS:Record<string,string>={open:'Открыта',in_progress:'В работе',waiting:'На согласовании',done:'Завершена',cancelled:'Отменена'};
const URGENCY=[{key:'overdue',note:'Нужны в первую очередь',icon:AlarmClock},{key:'today',note:'Запланировано на сегодня',icon:CalendarDays},{key:'week',note:'Ближайшие дни',icon:CalendarRange},{key:'later',note:'Можно спланировать заранее',icon:Clock3}];
const ACTION:Record<string,string>={in_progress:'Взять в работу',waiting:'На согласование',done:'Завершить',cancelled:'Отменить'};
const tone=(t:Item)=>t.status==='done'?'success':t.status==='cancelled'?'neutral':t.status==='waiting'?'warning':t.bucket==='overdue'?'error':'neutral';
function due(t:Item){if(t.bucket==='overdue')return t.overdue_days?`просрочена на ${t.overdue_days} дн.`:'просрочена сегодня';if(t.closed_at)return (t.status==='done'?'закрыта ':'отменена ')+timestamp(t.closed_at)+(t.closed_how?' · '+t.closed_how:'');return 'срок '+timestamp(t.due_at);}
const schema=z.object({title:z.string().trim().min(3,'Введите не менее 3 символов').max(200),role:z.string(),priority:z.enum(['normal','high']),due_days:z.number().min(1).max(365)});
function useChange(onDone?:()=>void){const client=useQueryClient();return useMutation({mutationFn:({task,status}:{task:{id:string;version:number};status:string})=>api('/tasks/'+task.id,'PATCH',{version:task.version,status}),
 onSettled:()=>{void client.invalidateQueries({queryKey:['tasks-v2']});void client.invalidateQueries({queryKey:['task']});void client.invalidateQueries({queryKey:['day']});onDone?.();}});}
export function Tasks({id}:{id?:string}){const user=useSession(),client=useQueryClient(),router=useRouter(),params=useSearchParams();
 const create=params.get('create')==='1';
 const dialog=<Dialog open={create} onOpenChange={open=>{if(!open)router.push('/tasks');}} title="Новая задача"><CreateTask onCreated={()=>{void client.invalidateQueries({queryKey:['tasks-v2']});void client.invalidateQueries({queryKey:['day']});router.push('/tasks?view=open');}}/></Dialog>;
 const exported=new URLSearchParams([...params.entries()].filter(([key])=>['role','source','status','q'].includes(key)));const view=params.get('view')??'';if(view==='closed')exported.set('closed','true');else if(view)exported.set('view',view);
 const action=<div className="fat-row"><Link className="fat-button fat-button-secondary" href="/tasks/recurring">Повторяющиеся</Link><Link className="fat-button fat-button-secondary" href="/tasks/templates">Типовые задачи</Link>{!id&&<a className="fat-button fat-button-secondary" download href={'/api/v2/tasks/export'+(exported.size?'?'+exported:'')}>Выгрузить в CSV</a>}{user.permissions.includes('tasks.write')&&<Button onClick={()=>router.push('/tasks?create=1')}><Plus size={16} aria-hidden="true"/>Создать задачу</Button>}</div>;
 if(id)return <><EntityHeader title="Задача" action={action}/><Link className="fat-button fat-button-secondary" href="/tasks">← Все задачи</Link><TaskDetail id={id}/>{dialog}</>;
 return <><EntityHeader title={user.roles.some(r=>r==='head'||r==='admin')?'Задачи команды':'Мои задачи'} description="Планируйте работу, следите за сроками и двигайтесь к результату вместе" action={action}/><Queue/>{dialog}</>;}
function Queue(){const user=useSession(),router=useRouter(),params=useSearchParams();
 const role=params.get('role')??'',source=params.get('source')??'',q=params.get('q')??'',fallback=params.get('view');
 const closed=fallback==='closed',status=params.get('status')??'',sort=params.get('sort')??'due';
 const [layout,setLayout]=useState<'board'|'cards'|'list'>('board');
 const [searchState,setSearchState]=useState({applied:q,draft:q});
 if(searchState.applied!==q)setSearchState({applied:q,draft:q});
 const search=searchState.applied===q?searchState.draft:q;
 const setSearch=(value:string)=>setSearchState({applied:q,draft:value});
 const [filtersOpen,setFiltersOpen]=useState(false);
 const [expanded,setExpanded]=useState<string[]>([]);
 const [bulkBusy,setBulkBusy]=useState(false);const bulkLock=useRef(false);const client=useQueryClient();
 const query=useQuery({queryKey:['tasks-v2',closed],queryFn:()=>api<Queue>('/v2/tasks'+(closed?'?closed=true':''))});
 const [selected,setSelected]=useState<string[]>([]);const [result,setResult]=useState('');const [limit,setLimit]=useState(PAGE);
 const set=(key:string,value:string)=>{const next=new URLSearchParams(params.toString());if(key!=='q'){if(search.trim())next.set('q',search.trim());else next.delete('q');}if(value)next.set(key,value);else next.delete(key);if(key==='view'&&(value==='closed')!==closed)next.delete('status');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks'+(next.size?'?'+next:''));};
 const change=useChange();
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const d=query.data,b=d.buckets;
 // Start with the complete workflow; urgency is an explicit filter.
 const view=fallback??'open';
 const words=search.toLowerCase().split(/\s+/).filter(Boolean);
 const shown=d.items.filter(t=>(closed||view==='open'||t.bucket===view)&&(!role||t.role===role)&&(!source||t.source===source)&&(!status||t.status===status)&&words.every(w=>(t.title+' '+(t.product?.name??'')+' '+(t.product?.code??'')+' '+(t.assignee_name??'')).toLowerCase().includes(w))).sort((a,b)=>sort==='priority'?Number(b.priority==='high')-Number(a.priority==='high')||Date.parse(a.due_at)-Date.parse(b.due_at):sort==='newest'?Date.parse(b.created_at)-Date.parse(a.created_at):Date.parse(a.due_at)-Date.parse(b.due_at));
 const writable=user.permissions.includes('tasks.write');
 const statuses=closed?['done','cancelled']:['open','in_progress','waiting'];
 const totals=Object.fromEntries(statuses.map(key=>[key,shown.filter(task=>task.status===key).length]));
 const single=statuses.filter(key=>totals[key]>0).length===1;
 const visible=layout==='board'?statuses.flatMap(key=>shown.filter(task=>task.status===key).slice(0,limit)):shown.slice(0,limit);
 const pickable=visible.filter(t=>writable&&t.can_update&&(t.status==='open'||t.status==='in_progress'));
 const chosen=pickable.filter(t=>selected.includes(t.id));
 const bulk=async(status:string)=>{if(bulkLock.current||change.isPending)return;bulkLock.current=true;setBulkBusy(true);
  let ok=0,failed=0;try{for(const t of chosen.filter(t=>status!=='in_progress'||t.status==='open')){try{await api('/tasks/'+t.id,'PATCH',{version:t.version,status});ok++;}catch{failed++;}}
   setSelected([]);setResult(`Изменено задач: ${ok}${failed?`, не удалось: ${failed} — проверьте актуальный статус и повторите`:''}`);
   await Promise.all([client.invalidateQueries({queryKey:['tasks-v2']}),client.invalidateQueries({queryKey:['task']}),client.invalidateQueries({queryKey:['day']})]);
  }finally{bulkLock.current=false;setBulkBusy(false);}};
 const reset=()=>{setSearch('');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks?view='+ (closed?'closed':'open'));};
 const count=(key:string)=>key==='open'?d.items.length:key==='closed'?null:b[key as Bucket];
 const renderTask=(t:Item)=>{const pick=pickable.includes(t),progress=t.progress;return <li key={t.id} className={styles.item} data-overdue={t.bucket==='overdue'} data-selected={selected.includes(t.id)}>
   <div className={styles.cardHead}>
    {pick?<input type="checkbox" disabled={bulkBusy} aria-label={'Выбрать: '+t.title} checked={selected.includes(t.id)} onChange={e=>setSelected(s=>e.target.checked?[...s,t.id]:s.filter(x=>x!==t.id))}/>:<span className={styles.readonlyIcon}>{t.status==='done'?<CheckCircle2 size={17} aria-hidden="true"/>:<Circle size={17} aria-hidden="true"/>}</span>}
    <span className={styles.origin} title={t.source_name}>{t.automatic?<Zap size={12} aria-hidden="true"/>:<ListChecks size={13} aria-hidden="true"/>}{t.source_name}</span>
    {t.priority==='high'&&<span className={styles.priority}><Flag size={11} aria-hidden="true"/>Высокий</span>}
   </div>
   <div className={styles.body}>
    <Link href={'/tasks/'+t.id} className={`fat-entity-link ${styles.title}`} title={t.title}>{t.title}</Link>
    <div className={styles.cardTags}><Badge tone={tone(t)}>{t.status_name}</Badge>{t.automatic&&<span className={styles.autoLabel}>Автоматическая</span>}</div>
    {t.product&&<Link className={styles.product} href={'/products/'+t.product.id}><Package size={15} aria-hidden="true"/><span><strong>{t.product.name}</strong><small>Артикул {t.product.code}</small></span><ArrowUpRight size={13} aria-hidden="true"/></Link>}
    <dl className={styles.cardFacts}>
     <div data-overdue={t.bucket==='overdue'&&!closed}><dt><CalendarDays size={12} aria-hidden="true"/>{closed?'Закрыта':'Срок выполнения'}</dt><dd><time dateTime={t.closed_at??t.due_at}>{timestamp(t.closed_at??t.due_at)}</time></dd>{!closed&&t.bucket==='overdue'&&<small>{due(t)}</small>}</div>
     <div><dt><UserRound size={12} aria-hidden="true"/>Ответственный</dt><dd className={styles.assignment}><span className={styles.avatar} aria-hidden="true">{t.assignee_name?t.assignee_name.trim().split(/\s+/).slice(0,2).map(word=>word[0]).join(''):<UserRound size={13}/>}</span><span>{t.assignee_name??t.role_name}</span></dd><small>{t.assignee_name?t.role_name:'По роли · лично не назначен'}</small></div>
    </dl>
    {!!progress?.total&&<div className={styles.progress}><div><span><ListChecks size={13} aria-hidden="true"/>Чек-лист</span><strong>{progress.done} / {progress.total}</strong></div><div className={styles.progressTrack} role="progressbar" aria-label={'Выполнение: '+t.title} aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}><i style={{width:`${progress.done/progress.total*100}%`}}/></div>{progress.next&&<p><span>Следующий шаг</span>{progress.next}</p>}</div>}
    <div className={styles.cardBottom}><span>Создана <time dateTime={t.created_at}>{timestamp(t.created_at)}</time></span>{closed&&t.closed_how&&<span>{t.closed_how}</span>}</div>
   </div>
   <div className={styles.actions}>
    {writable&&t.can_update&&t.next&&<Button size="small" disabled={change.isPending||bulkBusy} onClick={()=>change.mutate({task:t,status:t.next!})}>{ACTION[t.next]}<ArrowRight size={14} aria-hidden="true"/></Button>}
    <Button size="small" variant="ghost" aria-expanded={expanded.includes(t.id)} aria-controls={'task-preview-'+t.id} onClick={()=>setExpanded(ids=>ids.includes(t.id)?ids.filter(id=>id!==t.id):[...ids,t.id])}>{expanded.includes(t.id)?<ChevronUp size={14} aria-hidden="true"/>:<ChevronDown size={14} aria-hidden="true"/>}Детали</Button>
    {t.href&&<Link className="fat-button fat-button-secondary fat-button-small" href={t.href}>{t.link_label}<ArrowUpRight size={13} aria-hidden="true"/></Link>}
   </div>
   {expanded.includes(t.id)&&<div id={'task-preview-'+t.id} className={styles.preview}><TaskPreview id={t.id}/></div>}
  </li>;};
 return <>
 {!closed&&<section className={styles.urgency} aria-label="Задачи по срокам">{URGENCY.map(({key,note,icon:Icon})=><button key={key} className={"fat-record-option "+(styles.urgencyTile)} data-urgent={key==='overdue'} aria-pressed={view===key} onClick={()=>set('view',key)}><span>{VIEWS.find(v=>v.key===key)?.label}<Icon size={19} aria-hidden="true"/></span><strong>{b[key as Bucket]}</strong><small>{note}</small></button>)}</section>}
 <div className={styles.toolbar}>
  <div className="fat-chips" role="group" aria-label="Очередь задач">{VIEWS.filter(v=>v.key==='open'||v.key==='closed').map(v=>{const n=closed?(v.key==='closed'?d.items.length:null):count(v.key);return <button className="fat-control" key={v.key} aria-pressed={view===v.key} onClick={()=>set('view',v.key)}>{v.label}{n!==null?` · ${n}`:''}</button>;})}</div>
  <div className={styles.view} role="group" aria-label="Вид задач"><button className="fat-control" aria-pressed={layout==='board'} onClick={()=>setLayout('board')}><Columns3 size={16} aria-hidden="true"/>Доска</button><button className="fat-control" aria-pressed={layout==='cards'} onClick={()=>setLayout('cards')}><LayoutGrid size={16} aria-hidden="true"/>Карточки</button><button className="fat-control" aria-pressed={layout==='list'} onClick={()=>setLayout('list')}><List size={16} aria-hidden="true"/>Список</button></div>
 </div>
 <div className={'fat-filters '+styles.filters}>
  <div className={styles.filterBar}><label className={styles.searchLabel}>Поиск<SearchInput label="Поиск" value={search} placeholder="Найти задачу, товар или исполнителя" onValueChange={value=>{setSearch(value);setSelected([]);setLimit(PAGE);}} onClear={()=>set('q','')} onBlur={()=>{if(search.trim()!==q)set('q',search.trim());}} onKeyDown={event=>{if(event.key==='Enter')set('q',search.trim());}}/></label>
  <Button variant="secondary" aria-expanded={filtersOpen} aria-controls="task-queue-filters" onClick={()=>setFiltersOpen(value=>!value)}><SlidersHorizontal size={15} aria-hidden="true"/>Фильтры{[role,source,status].filter(Boolean).length?` · ${[role,source,status].filter(Boolean).length}`:''}</Button>
  <Link className="fat-button fat-button-secondary" href="/tasks/approvals">Согласования <ArrowUpRight size={14} aria-hidden="true"/></Link>
  {(role||source||search||status)&&<Button variant="secondary" onClick={reset}>Сбросить фильтры</Button>}
  </div><div id="task-queue-filters" className={styles.advanced} hidden={!filtersOpen}>
  {d.roles.length>1&&<label>Роль<select value={role} onChange={e=>set('role',e.target.value)}><option value="">Все роли</option>{d.roles.map(r=><option key={r.key} value={r.key}>{r.name} · {r.count}</option>)}</select></label>}
  <label>Откуда<select value={source} onChange={e=>set('source',e.target.value)}><option value="">Все источники</option>{d.sources.map(s=><option key={s.key} value={s.key}>{s.name} · {s.count}</option>)}</select></label>
  <label>Статус<select value={status} onChange={e=>set('status',e.target.value)}><option value="">Все статусы</option>{(closed?['done','cancelled']:['open','in_progress','waiting']).map(key=><option key={key} value={key}>{STATUS[key]}</option>)}</select></label>
  <label>Порядок<select value={sort} onChange={e=>set('sort',e.target.value)}><option value="due">Сначала ближайший срок</option><option value="priority">Сначала высокий приоритет</option><option value="newest">Сначала новые</option></select></label>
  </div>
 </div>
 {result&&<p className="fat-notice" role="status">{result}</p>}
 {change.error&&<ErrorState error={change.error}/>}
 {chosen.length>0&&<div className={styles.bulk}><span>Выбрано: {chosen.length}</span>{chosen.some(t=>t.status==='open')&&<Button disabled={bulkBusy||change.isPending} onClick={()=>void bulk('in_progress')}>Взять в работу</Button>}<Button variant="secondary" disabled={bulkBusy||change.isPending} onClick={()=>void bulk('cancelled')}>Отменить</Button><Button variant="secondary" disabled={bulkBusy} onClick={()=>setSelected([])}>Снять выбор</Button></div>}
 <p className={styles.resultCount} role="status">Найдено: {shown.length}{d.more?' · в загруженной очереди':''}{bulkBusy?' · обновляем задачи…':''}</p>
 {shown.length?<section aria-label="Очередь задач" className={styles.queue} data-layout={layout}>
  {pickable.length>1&&<label className={styles.all}><input type="checkbox" disabled={bulkBusy} checked={chosen.length===pickable.length} onChange={e=>setSelected(e.target.checked?pickable.map(t=>t.id):[])}/>Выбрать все на экране</label>}
  {layout==='board'?<div className={styles.board} data-single={single} style={{'--task-columns':single?statuses.map(key=>totals[key]?'minmax(0,1fr)':'170px').join(' '):`repeat(${statuses.length},minmax(0,1fr))`} as CSSProperties} role="region" tabIndex={0} aria-label="Доска по статусам">{statuses.map(key=>{const tasks=visible.filter(task=>task.status===key);return <section className={styles.column} key={key} data-status={key} data-empty={!totals[key]} aria-label={STATUS[key]}><div className={styles.columnHead}><span className={styles.statusDot}/><h2>{key==='open'?'К выполнению':STATUS[key]}</h2><span>{totals[key]}</span></div><ul className={styles.list}>{tasks.map(renderTask)}</ul>{!tasks.length&&<div className={styles.emptyColumn}><CheckCircle2 size={19} aria-hidden="true"/><span>{key==='open'?'Новых задач нет':key==='in_progress'?'Здесь будут задачи в работе':key==='waiting'?'Нет задач на согласовании':'Задач пока нет'}</span></div>}</section>;})}</div>:<ul className={styles.list}>{visible.map(renderTask)}</ul>}{shown.length>visible.length&&<div className={styles.more}><Button variant="secondary" onClick={()=>setLimit(l=>l+PAGE)}>Показать ещё задачи · осталось {shown.length-visible.length}</Button></div>}</section>
 :<EmptyState title={role||source||search||status?'Задач с такими условиями нет':closed?`За ${d.closed_days} дней закрытых задач нет`:view==='overdue'?'Просроченных задач нет':'Задач с такими условиями нет'} description={closed?'Здесь появятся задачи, которые закрыли люди или правила.':'Посмотрите всю очередь или измените фильтры, чтобы спланировать следующий шаг.'} action={<div className="fat-row"><Button variant="secondary" onClick={()=>{setSearch('');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks?view=open');}}>Все открытые задачи</Button>{writable&&<Link className="fat-button fat-button-primary" href="/tasks?create=1">Создать задачу</Link>}</div>}/>}
 {d.more&&<p className="fat-muted fat-footnote">Показаны первые {d.items.length} задач.</p>}
 {closed&&<p className="fat-muted fat-footnote">Закрытые и отменённые за {d.closed_days} дней. Задачи от правил закрываются сами, когда причины больше нет: товар появился на складе, загрузка восстановилась.</p>}
 </>;}
type Template={code:string;title:string;role:string;calendar_sla_minutes:number;checklist:{key:string;label:string}[]};
// A free task, or one from a template that brings its steps and role.
function CreateTask({onCreated}:{onCreated:()=>void}){const user=useSession();const form=useForm<z.infer<typeof schema>>({resolver:zodResolver(schema),defaultValues:{title:'',role:user.roles[0],priority:'normal',due_days:2}});
 const templates=useQuery({queryKey:['task-templates'],queryFn:()=>api<{rows:Template[]}>('/task-types')});const [code,setCode]=useState('');
 const roles=Object.entries(roleNames).filter(([role])=>user.roles.some(r=>r==='admin'||r==='head')||user.roles.includes(role));
 const usable=(templates.data?.rows??[]).filter(t=>roles.some(([role])=>role===t.role)).sort((a,b)=>a.title.localeCompare(b.title,'ru'));
 const template=usable.find(t=>t.code===code);
 const pick=(next:string)=>{setCode(next);const t=usable.find(x=>x.code===next);if(t){form.setValue('title',t.title);form.setValue('role',t.role);form.setValue('due_days',Math.max(1,Math.round(t.calendar_sla_minutes/1440)));}};
 const mutation=useMutation({mutationFn:(body:z.infer<typeof schema>)=>template?api('/task-types/'+template.code+'/create','POST',{title:body.title,due_minutes:body.due_days*1440}):api('/tasks','POST',body),onSuccess:onCreated});
 return <form onSubmit={form.handleSubmit(body=>mutation.mutate(body))}>
  {usable.length>0&&<label>Шаблон<select value={code} onChange={e=>pick(e.target.value)}><option value="">Без шаблона</option>{usable.map(t=><option key={t.code} value={t.code}>{t.title}</option>)}</select></label>}
  {template&&<div className="fat-muted"><strong>Шаги из шаблона</strong><ol style={{margin:'4px 0 0',paddingLeft:20}}>{template.checklist.map(s=><li key={s.key}>{s.label}</li>)}</ol></div>}
  <label>Название<input {...form.register('title')} maxLength={200}/></label>{form.formState.errors.title&&<p role="alert">{form.formState.errors.title.message}</p>}
  <label>Исполнитель по роли<select {...form.register('role')}>{roles.filter(([key])=>!template||key===template.role).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
  <label>Срок, дней<input type="number" {...form.register('due_days',{valueAsNumber:true})} min={1} max={365}/></label>
  {!template&&<label>Приоритет<select {...form.register('priority')}><option value="normal">Обычный</option><option value="high">Высокий</option></select></label>}
  {mutation.error&&<ErrorState error={mutation.error}/>}<Button disabled={mutation.isPending} type="submit">Создать</Button></form>;}
function TaskDetail({id}:{id:string}){const user=useSession();
 const query=useQuery({queryKey:['task',id],queryFn:()=>api<Detail>('/v2/tasks/'+id)});
 const change=useChange();
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error}/>;
 const task=query.data;
 const transitions:Record<string,string[]>={open:['in_progress','cancelled'],in_progress:['waiting','done','cancelled'],waiting:['in_progress',...(user.permissions.includes('tasks.approve')?['done']:[]),'cancelled']};
 return <>
 <section className="fat-panel"><h2>{task.priority==='high'&&!task.automatic&&<span className={styles.high} title="Высокий приоритет" aria-label="Высокий приоритет">!</span>}{task.title}</h2>
  <p><Badge tone={tone(task)}>{task.status_name}</Badge>{task.bucket==='overdue'&&<> <Badge tone="error">{due(task)}</Badge></>}</p>
  <dl className="fat-detail">
   <div><dt>Роль</dt><dd>{task.role_name}{task.assignee_name?' · '+task.assignee_name:''}</dd></div>
   <div><dt>Срок</dt><dd>{timestamp(task.due_at)}</dd></div>
   <div><dt>Откуда</dt><dd>{task.source_name}</dd></div>
   <div><dt>Создана</dt><dd>{timestamp(task.created_at)}</dd></div>
   {task.product&&<div><dt>Товар</dt><dd><Link className="fat-link" href={'/products/'+task.product.id}>{task.product.name}</Link></dd></div>}
   <div><dt>Приоритет</dt><dd>{task.priority==='high'?'Высокий':'Обычный'}</dd></div>
  </dl>
  <TaskEdit key={task.version} task={task} manager={user.permissions.includes('team.write')} roleName={task.role_name}/>
  <TaskChecklist task={task} writable={user.permissions.includes('tasks.write')}/>
  {task.context&&<TaskContext context={task.context}/>}
  {task.related.length>0&&task.product&&<div className={styles.related}><h3>Ещё по товару «{task.product.name}»</h3><ul>{task.related.map(r=><li key={r.id}><Link className="fat-link" href={'/tasks/'+r.id}>{r.title}</Link><small>{r.source_name} · {r.role_name} · {r.bucket==='overdue'?<span className="fat-negative">{r.overdue_days?`просрочена на ${r.overdue_days} дн.`:'просрочена сегодня'}</span>:'срок '+timestamp(r.due_at)}</small></li>)}</ul></div>}
  {change.error&&<ErrorState error={change.error}/>}
  <div className={'fat-row '+styles.detailActions}>{task.href&&<Link className="fat-button fat-button-primary" href={task.href}>Открыть: {task.link_label}</Link>}
   {task.can_update&&user.permissions.includes('tasks.write')&&(transitions[task.status]??[]).map(status=><Button key={status} variant="secondary" disabled={change.isPending} onClick={()=>change.mutate({task,status})}>{ACTION[status]}</Button>)}</div>
  {task.automatic&&(task.status==='open'||task.status==='in_progress')&&<p className="fat-muted">Задачу создало правило. Она закроется сама, когда причины не станет, — закрывать вручную не обязательно.</p>}
 </section>
 {task.history.length>0&&<section className="fat-panel"><h2>История</h2><ul className="fat-list">{task.history.map((h,i)=><li key={i}>{h.from?`${STATUS[h.from]??h.from} → ${STATUS[h.to]??h.to}`:STATUS[h.to]??h.to}<small className={styles.meta}><span>{timestamp(h.at)}</span><span>{h.how}</span></small></li>)}</ul></section>}
 <TaskTime id={task.id}/>
 <section className="fat-panel"><h2>Обсуждение</h2><DiscussionThread kind="task" identity={task.id} user={user}/></section>
 </>;}

function TaskContext({context}:{context:Context}){return <div className={styles.context}><h3>Почему эта задача</h3>
 {context.facts.length>0&&<dl className="fat-detail">{context.facts.map(f=><div key={f.label}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>}
 {context.quote&&<blockquote className="fat-quote">{context.quote}</blockquote>}
 {context.lines.length>0&&<>{context.title&&<strong>{context.title}</strong>}<ul>{context.lines.map(l=><li key={l}>{l}</li>)}</ul></>}
 </div>;}
function TaskPreview({id}:{id:string}){
 const query=useQuery({queryKey:['task',id],queryFn:()=>api<Detail>('/v2/tasks/'+id)});
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const task=query.data;
 return <>{task.context?<TaskContext context={task.context}/>:<p className="fat-muted">{task.automatic?'Задача создана автоматически. Подробности и обсуждение доступны в её карточке.':'Задача поставлена вручную. Уточнения можно оставить в обсуждении.'}</p>}<Link href={'/tasks/'+id} className="fat-button fat-button-secondary fat-more-link">Открыть задачу и обсуждение →</Link></>;
}
