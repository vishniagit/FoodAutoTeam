'use client';
import {ProductGuide} from '../products/ProductGuide';
import {useWorkspaceNavigation} from '../../ui/WorkspaceNavigationContext';
import {useEffect,useRef,useState,type DragEvent} from 'react';
import {GripVertical,CalendarDays,LayoutGrid,List,ChevronDown,ChevronUp,Download,Columns3,Flag,UserRound,Plus,SlidersHorizontal,Circle,Zap,ListChecks,Package} from 'lucide-react';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {useForm,useWatch} from 'react-hook-form';
import {z} from 'zod';
import {zodResolver} from '@hookform/resolvers/zod';
import {taskQueueHref} from '../../lib/taskNavigation';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {timestamp} from '../../lib/format';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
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
type Queue={total?:number;items:Item[];closed:boolean;more:boolean;closed_days:number;buckets:Record<Bucket,number>;roles:Count[];sources:Count[]};
type Context={facts:{label:string;value:string}[];quote:string|null;title:string|null;lines:string[]};
type Related={id:string;title:string;source_name:string;role_name:string;bucket:Bucket|null;overdue_days:number;due_at:string;status_name:string};
type Detail=Item&Editable&Checkable&{related:Related[];object_ref:string|null;history:{at:string;from:string|null;to:string;how:string}[];context:Context|null};
const VIEWS:{key:string;label:string}[]=[{key:'overdue',label:'Просрочено'},{key:'today',label:'Сегодня'},{key:'week',label:'На неделе'},{key:'later',label:'Позже'},{key:'open',label:'Все открытые'},{key:'closed',label:'Завершённые'}];
const PAGE=50;
const STATUS:Record<string,string>={open:'Открыта',in_progress:'В работе',waiting:'На согласовании',done:'Завершена',cancelled:'Отменена'};
const URGENCY=[{key:'overdue',note:'Нужны в первую очередь'},{key:'today',note:'Запланировано на сегодня'},{key:'week',note:'Ближайшие дни'},{key:'later',note:'Можно спланировать заранее'}];
const ACTION:Record<string,string>={in_progress:'Взять в работу',waiting:'На согласование',done:'Завершить',cancelled:'Отменить'};
const tone=(t:Item)=>t.status==='done'?'success':t.status==='cancelled'?'neutral':t.status==='waiting'?'warning':t.bucket==='overdue'?'error':'neutral';
function due(t:Item){if(t.bucket==='overdue')return t.overdue_days?`просрочена на ${t.overdue_days} дн.`:'просрочена сегодня';if(t.closed_at)return (t.status==='done'?'закрыта ':'отменена ')+timestamp(t.closed_at)+(t.closed_how?' · '+t.closed_how:'');return 'срок '+timestamp(t.due_at);}
const schema=z.object({title:z.string().trim().min(3,'Введите не менее 3 символов').max(200),role:z.string(),priority:z.enum(['normal','high']),due_days:z.number().int('Введите целое число дней').min(1).max(365)});
function useChange(onDone?:()=>void){const client=useQueryClient();return useMutation({onMutate:()=>client.cancelQueries({queryKey:['tasks-v2']}),mutationFn:({task,status}:{task:{id:string;version:number};status:string})=>api('/tasks/'+task.id,'PATCH',{version:task.version,status}),
 onSettled:async()=>{await Promise.all([client.invalidateQueries({queryKey:['tasks-v2']}),client.invalidateQueries({queryKey:['task']}),client.invalidateQueries({queryKey:['day']})]);onDone?.();}});}
export function Tasks({id}:{id?:string}){const user=useSession(),client=useQueryClient(),router=useRouter(),params=useSearchParams();
 const create=params.get('create')==='1',queueHref=taskQueueHref(id?params.get('queue'):params.toString());
 const createHref=queueHref+(queueHref.includes('?')?'&':'?')+'create=1';
 const dialog=<GuardedDialog open={create&&user.permissions.includes('tasks.write')} onOpenChange={open=>{if(!open)router.push(queueHref);}} title="Новая задача"><CreateTask onCreated={()=>{void client.invalidateQueries({queryKey:['tasks-v2']});void client.invalidateQueries({queryKey:['day']});router.push(queueHref);}}/></GuardedDialog>;
 const exported=new URLSearchParams([...params.entries()].filter(([key])=>['role','source','status','q','scope'].includes(key)));const view=params.get('view')??'';if(view==='closed')exported.set('closed','true');else if(view)exported.set('view',view);
 const action=<div className={styles.headerActions}>{!id&&<a className="fat-button fat-button-secondary" download href={'/api/v2/tasks/export'+(exported.size?'?'+exported:'')}><Download size={16} aria-hidden="true"/>Экспорт CSV</a>}{user.permissions.includes('tasks.write')&&<Button onClick={()=>router.push(createHref)}><Plus size={16} aria-hidden="true"/><span>Создать задачу</span></Button>}</div>;
 if(id)return <><EntityHeader title="Задача" action={action}/><Link className="fat-button fat-button-secondary" href={queueHref}>← Все задачи</Link><TaskDetail id={id}/>{dialog}</>;
 return <div className={styles.workspace}><EntityHeader title="Задачи" action={action}/><Queue key={params.get('scope')??'team'}/>{dialog}</div>;}
function Queue(){const managedNavigation=useWorkspaceNavigation();const user=useSession(),router=useRouter(),params=useSearchParams();
 const board=useRef<HTMLDivElement>(null);
 const role=params.get('role')??'',source=params.get('source')??'',q=params.get('q')??'',fallback=params.get('view');
 const closed=fallback==='closed',status=params.get('status')??'',sort=params.get('sort')??'due';
 const [layout,setLayout]=useState<'board'|'cards'|'list'>(()=>params.get('layout')==='list'?'list':params.get('layout')==='cards'?'cards':'board');
 const [dragged,setDragged]=useState<string|null>(null),[dropTarget,setDropTarget]=useState<string|null>(null);const moveLock=useRef(false);
 const [searchState,setSearchState]=useState({applied:q,draft:q});
 if(searchState.applied!==q)setSearchState({applied:q,draft:q});
 const search=searchState.applied===q?searchState.draft:q;
 const setSearch=(value:string)=>setSearchState({applied:q,draft:value});
 const searchDraft=(value:string)=>{setSearch(value);setSelected([]);setLimit(PAGE);const next=new URLSearchParams(params.toString());if(value.trim())next.set('q',value);else next.delete('q');window.history.replaceState(null,'','/tasks'+(next.size?'?'+next:''));};
 const [filtersOpen,setFiltersOpen]=useState(false);
 const [expanded,setExpanded]=useState<string[]>([]);
 const [bulkBusy,setBulkBusy]=useState(false);const bulkLock=useRef(false),alive=useRef(true),bulkAbort=useRef<AbortController|null>(null);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;bulkAbort.current?.abort()}},[]);const client=useQueryClient();
 const scope=params.get('scope')??'team';
 const [loaded,setLoaded]=useState(300);const [opened,setOpened]=useState<string|null>(null);
 const request=new URLSearchParams();if(closed)request.set('closed','true');if(scope==='mine')request.set('scope','mine');if(loaded>300)request.set('limit',String(loaded));
 for(const [key,value] of Object.entries({q:search.trim(),role,source,status,view:fallback==='closed'||fallback==='open'?'':fallback??'',sort:sort==='due'?'':sort}))if(value)request.set(key,value);
 const query=useQuery({queryKey:['tasks-v2',closed,scope,loaded,request.toString()],queryFn:({signal})=>api<Queue>('/v2/tasks'+(request.size?'?'+request:''),'GET',undefined,{signal}),placeholderData:previous=>previous});
 const completedRequest=new URLSearchParams(request);completedRequest.set('closed','true');completedRequest.delete('view');completedRequest.delete('status');
 const completed=useQuery({queryKey:['tasks-v2','board-done',scope,completedRequest.toString()],queryFn:({signal})=>api<Queue>('/v2/tasks?'+completedRequest,'GET',undefined,{signal}),enabled:layout==='board'&&!closed,placeholderData:previous=>previous});
 const [selected,setSelected]=useState<string[]>([]);const [result,setResult]=useState('');const [limit,setLimit]=useState(PAGE);
 const set=(key:string,value:string)=>{const next=new URLSearchParams(params.toString());if(key!=='q'){if(search.trim())next.set('q',search.trim());else next.delete('q');}if(value)next.set(key,value);else next.delete(key);if(key==='view'&&(value==='closed')!==closed)next.delete('status');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks'+(next.size?'?'+next:''));};
 const change=useChange();
 useEffect(()=>{const element=board.current;if(!element)return;const measure=()=>element.style.setProperty('--board-top',Math.round(element.getBoundingClientRect().top+window.scrollY)+'px');measure();const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(measure):null;observer?.observe(element.closest('main')??element.parentElement!);window.addEventListener('resize',measure);return()=>{observer?.disconnect();window.removeEventListener('resize',measure)}},[layout,filtersOpen,closed,query.isPending]);
 if(query.isPending)return <Skeleton/>;
 if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const d=query.data,b=d.buckets;
 // Start with the complete workflow; urgency is an explicit filter.
 const view=fallback??'open';
 const words=search.toLowerCase().split(/\s+/).filter(Boolean);
 const boardDone=layout==='board'&&!closed?(completed.data?.items??[]).filter(t=>t.status==='done'&&!d.items.some(item=>item.id===t.id)):[];
 const shown=[...d.items,...boardDone].filter(t=>(closed||view==='open'||t.bucket===view)&&(!role||t.role===role)&&(!source||t.source===source)&&(!status||t.status===status)&&words.every(w=>(t.title+' '+(t.product?.name??'')+' '+(t.product?.code??'')+' '+(t.assignee_name??'')).toLowerCase().includes(w))).sort((a,b)=>sort==='priority'?Number(b.priority==='high')-Number(a.priority==='high')||Date.parse(a.due_at)-Date.parse(b.due_at):sort==='newest'?Date.parse(b.created_at)-Date.parse(a.created_at):Date.parse(a.due_at)-Date.parse(b.due_at));
 const writable=user.permissions.includes('tasks.write');
 const statuses=closed?['done','cancelled']:['open','in_progress','waiting','done'];
 const totals=Object.fromEntries(statuses.map(key=>[key,shown.filter(task=>task.status===key).length]));
 const visible=layout==='board'?statuses.flatMap(key=>shown.filter(task=>task.status===key).slice(0,limit)):shown.slice(0,limit);
 const pickable=visible.filter(t=>writable&&t.can_update&&(t.status==='open'||t.status==='in_progress'));
 const chosen=pickable.filter(t=>selected.includes(t.id));
 const bulk=async(status:string)=>{if(bulkLock.current||change.isPending)return;bulkLock.current=true;setBulkBusy(true);
  let ok=0,failed=0;try{for(const t of chosen.filter(t=>status!=='in_progress'||t.status==='open')){if(!alive.current)break;const controller=new AbortController();bulkAbort.current=controller;try{await api('/tasks/'+t.id,'PATCH',{version:t.version,status},{signal:controller.signal});ok++;}catch{failed++;}}
   if(!alive.current)return;
   setSelected([]);setResult(`Изменено задач: ${ok}${failed?`, не удалось: ${failed} — проверьте актуальный статус и повторите`:''}`);
   await Promise.all([client.invalidateQueries({queryKey:['tasks-v2']}),client.invalidateQueries({queryKey:['task']}),client.invalidateQueries({queryKey:['day']})]);
  }finally{bulkLock.current=false;bulkAbort.current=null;if(alive.current)setBulkBusy(false);}};
 const destinations=(t:Item)=>!writable||!t.can_update?[]:({open:['in_progress'],in_progress:['waiting','done'],waiting:['in_progress',...(user.permissions.includes('tasks.approve')?['done']:[])]} as Record<string,string[]>)[t.status]??[];
 const draggedTask=shown.find(t=>t.id===dragged);
 const move=async(t:Item,target:string)=>{if(moveLock.current||bulkBusy||change.isPending||!destinations(t).includes(target))return;moveLock.current=true;setDragged(null);setDropTarget(null);setResult('');try{await change.mutateAsync({task:t,status:target});setResult(`Задача «${t.title}» → ${STATUS[target]}`);}catch{/* The mutation error is displayed below; a refetch restores the current status. */}finally{moveLock.current=false;}};
 const drop=(event:DragEvent<HTMLElement>,target:string)=>{event.preventDefault();const task=shown.find(t=>t.id===(dragged??event.dataTransfer.getData('text/plain')));setDragged(null);setDropTarget(null);if(task)void move(task,target);};
 const switchLayout=(next:'board'|'cards'|'list')=>{setLayout(next);const values=new URLSearchParams(params);values.set('layout',next);router.replace('/tasks?'+values,{scroll:false});};
 const viewSwitch=<div className={styles.view} role="group" aria-label="Вид задач"><button className="fat-control" aria-pressed={layout==='board'} onClick={()=>switchLayout('board')}><Columns3 size={15} aria-hidden="true"/>Доска</button><button className="fat-control" aria-pressed={layout==='list'} onClick={()=>switchLayout('list')}><List size={15} aria-hidden="true"/>Список</button><button className="fat-control" aria-pressed={layout==='cards'} onClick={()=>switchLayout('cards')}><LayoutGrid size={15} aria-hidden="true"/>Карточки</button></div>;
 const reset=()=>{setSearch('');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks?view='+ (closed?'closed':'open')+(scope==='mine'?'&scope=mine':''));};
 const renderTask=(t:Item)=>{const pick=pickable.includes(t),progress=t.progress;
  if(layout==='list')return <li key={t.id} className={styles.taskRow} data-overdue={t.bucket==='overdue'} data-selected={selected.includes(t.id)}>
   <div className={styles.rowSelect}>{pick?<input type="checkbox" disabled={bulkBusy} aria-label={'Выбрать: '+t.title} checked={selected.includes(t.id)} onChange={e=>setSelected(s=>e.target.checked?[...s,t.id]:s.filter(x=>x!==t.id))}/>:<Circle size={17} aria-hidden="true"/>}</div>
   <div className={styles.taskName}><Link href={'/tasks/'+t.id+'?queue='+encodeURIComponent(params.toString())} className="fat-entity-link" title={t.title} onClick={event=>{if(!event.ctrlKey&&!event.metaKey&&!event.shiftKey){event.preventDefault();setOpened(t.id);}}}>{t.priority==='high'&&<Flag size={12} aria-label="Высокий приоритет"/>}{t.title}</Link>
    <div className={styles.rowMeta}>{t.product&&<Link className="fat-link" href={'/products/'+t.product.id}>{t.product.code} · {t.product.name}</Link>}<span>{t.source_name}</span></div>
    {!!progress?.total&&<div className={styles.rowProgress}><span>Чек-лист {progress.done} / {progress.total}</span><span className={styles.rowTrack} role="progressbar" aria-label={'Выполнение: '+t.title} aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}><i style={{width:`${progress.done/progress.total*100}%`}}/></span>{progress.next&&<span className={styles.nextStep}>{progress.next}</span>}</div>}
   </div>
   <div className={styles.rowStatus}><Badge tone={tone(t)}>{t.status_name}</Badge></div>
   <div className={styles.rowDue} title={due(t)}><span className="fat-sr">Срок выполнения</span><time dateTime={t.closed_at??t.due_at}>{timestamp(t.closed_at??t.due_at)}</time>{!closed&&t.bucket==='overdue'&&<small>Просрочено</small>}</div>
   <div className={styles.rowAssignee}><span className="fat-sr">Ответственный</span><span className={styles.avatar} aria-hidden="true">{t.assignee_name?t.assignee_name.trim().split(/\s+/).slice(0,2).map(w=>w[0]).join(''):<UserRound size={13}/>}</span><span>{t.assignee_name??t.role_name}</span></div>
   <div className={styles.rowActions}>{writable&&t.can_update&&t.next&&<Button size="small" variant="secondary" disabled={change.isPending||bulkBusy} onClick={()=>change.mutate({task:t,status:t.next!})}>{ACTION[t.next]}</Button>}<Button size="small" variant="ghost" aria-expanded={expanded.includes(t.id)} aria-controls={'task-preview-'+t.id} onClick={()=>setExpanded(ids=>ids.includes(t.id)?ids.filter(id=>id!==t.id):[...ids,t.id])}>{expanded.includes(t.id)?<ChevronUp size={14}/>:<ChevronDown size={14}/>}Детали</Button></div>
   {expanded.includes(t.id)&&<div id={'task-preview-'+t.id} className={styles.rowPreview}><TaskPreview id={t.id}/></div>}
  </li>;
  const targets=destinations(t),canDrag=layout==='board'&&targets.length>0&&!change.isPending&&!bulkBusy;
  return <li key={t.id} className={styles.item} data-overdue={t.bucket==='overdue'} data-selected={selected.includes(t.id)} data-dragging={dragged===t.id} data-task-id={t.id} draggable={canDrag}
   onDragStart={event=>{if(!canDrag){event.preventDefault();return;}event.dataTransfer.setData('text/plain',t.id);event.dataTransfer.effectAllowed='move';setDragged(t.id);setResult('');}}
   onDragEnd={()=>{setDragged(null);setDropTarget(null);}}>
   <div className={styles.cardHead}>
    {pick&&<input type="checkbox" disabled={bulkBusy} aria-label={'Выбрать: '+t.title} checked={selected.includes(t.id)} onChange={e=>setSelected(s=>e.target.checked?[...s,t.id]:s.filter(x=>x!==t.id))}/>}
    <span className={styles.origin} title={t.source_name}>{t.automatic?<Zap size={11} aria-hidden="true"/>:<ListChecks size={12} aria-hidden="true"/>}{t.source_name}</span>
    {t.priority==='high'&&<Flag className={styles.priorityFlag} size={13} aria-label="Высокий приоритет"/>}
    {canDrag&&<GripVertical size={14} className={styles.dragGrip} aria-label="Можно перетащить в другую колонку"/>}
   </div>
   <Link href={'/tasks/'+t.id+'?queue='+encodeURIComponent(params.toString())} className={`fat-entity-link ${styles.title}`} title={t.title} draggable={false} onClick={event=>{if(!event.ctrlKey&&!event.metaKey&&!event.shiftKey){event.preventDefault();setOpened(t.id);}}}>{t.title}</Link>
   {t.product&&<Link className={styles.cardProduct} href={'/products/'+t.product.id} draggable={false} title={t.product.name}><Package size={12} aria-hidden="true"/>{t.product.code} · {t.product.name}</Link>}
   {!!progress?.total&&<div className={styles.rowProgress}><span>{progress.done} / {progress.total} шагов</span><span className={styles.rowTrack} role="progressbar" aria-label={'Выполнение: '+t.title} aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}><i style={{width:`${progress.done/progress.total*100}%`}}/></span>{progress.next&&<span className={styles.nextStep}>{progress.next}</span>}</div>}
   <div className={styles.cardFooter}><span className={styles.cardDate} data-overdue={!closed&&t.bucket==='overdue'} title={due(t)}><CalendarDays size={12} aria-hidden="true"/><span className="fat-sr">Срок выполнения</span><time dateTime={t.closed_at??t.due_at}>{timestamp(t.closed_at??t.due_at)}</time></span><span className={styles.cardOwner} title={t.assignee_name??t.role_name}><span className="fat-sr">Ответственный</span><span className={styles.avatar} aria-hidden="true">{t.assignee_name?t.assignee_name.trim().split(/\s+/).slice(0,2).map(w=>w[0]).join(''):<UserRound size={12}/>}</span><span>{t.assignee_name??t.role_name}</span></span></div>
   <div className={styles.cardControls}>{targets.length>0?<label className={styles.statusSelect}><span className="fat-sr">Переместить: {t.title}</span><select data-ui="compact-control" aria-label={'Переместить: '+t.title} value="" disabled={change.isPending||bulkBusy} onChange={e=>void move(t,e.target.value)}><option value="">{layout==='board'?'Переместить…':t.status_name}</option>{targets.map(key=><option key={key} value={key}>{STATUS[key]}</option>)}</select></label>:<span className={styles.readonlyStatus}>{layout==='board'?'':t.status_name}</span>}<Button size="small" variant="ghost" aria-expanded={expanded.includes(t.id)} aria-controls={'task-preview-'+t.id} onClick={()=>setExpanded(ids=>ids.includes(t.id)?ids.filter(id=>id!==t.id):[...ids,t.id])}>{expanded.includes(t.id)?<ChevronUp size={12}/>:<ChevronDown size={12}/>}Детали</Button></div>
   {expanded.includes(t.id)&&<div id={'task-preview-'+t.id} className={styles.preview}><TaskPreview id={t.id}/></div>}
  </li>;};
 const resultSummary=<>{layout==='board'&&!closed?'Открытых найдено: ':'Найдено: '}{d.total??d.items.length}{d.more?' · загружено из очереди: '+d.items.length:''}{layout==='board'&&!closed?' · завершённых на доске: '+shown.filter(t=>t.status==='done').length+' · показано карточек: '+visible.length:''}{bulkBusy?' · обновляем задачи…':query.isFetching?' · обновляем список…':''}</>;
 return <>
 {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
 {!managedNavigation&&<div className={styles.queueTop}><div className="fat-chips" role="group" aria-label="Принадлежность задач"><button className="fat-control" aria-pressed={scope==='mine'} onClick={()=>set('scope','mine')}>Мои задачи</button><button className="fat-control" aria-pressed={scope==='team'} onClick={()=>set('scope','team')}>Задачи команды</button></div><ProductGuide section="tasks"/></div>}
 <div className={styles.urgency} role="group" aria-label="Задачи по срокам">{VIEWS.filter(v=>v.key==='open'||v.key==='closed').map(v=><button className={styles.queueTab} key={v.key} aria-pressed={view===v.key} onClick={()=>set('view',v.key)}>{v.label}{v.key==='open'&&!closed&&<span>{d.total??d.items.length}</span>}</button>)}{!closed&&URGENCY.map(({key,note})=><button key={key} className={styles.queueTab} title={note} data-urgent={key==='overdue'} aria-pressed={view===key} onClick={()=>set('view',key)}>{VIEWS.find(v=>v.key===key)?.label}<span>{b[key as Bucket]}</span></button>)}</div>
 <div className={'fat-filters '+styles.filters}>
  <div className={styles.filterBar}><label className={styles.searchLabel}>Поиск<SearchInput label="Поиск" value={search} placeholder="Найти задачу, товар или исполнителя" onValueChange={searchDraft} onClear={()=>set('q','')} onBlur={()=>{if(search.trim()!==q)set('q',search.trim());}} onKeyDown={event=>{if(event.key==='Enter')set('q',search.trim());}}/></label>
  <Button variant="secondary" aria-expanded={filtersOpen} aria-controls="task-queue-filters" onClick={()=>setFiltersOpen(value=>!value)}><SlidersHorizontal size={15} aria-hidden="true"/>Фильтры{[role,source,status].filter(Boolean).length?` · ${[role,source,status].filter(Boolean).length}`:''}</Button>{viewSwitch}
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
 {layout!=='board'&&<p className={styles.resultCount} role="status">{resultSummary}</p>}
 {shown.length||layout==='board'?<section aria-label="Очередь задач" className={styles.queue} data-layout={layout}>
  {pickable.length>1&&<label className={styles.all}><input type="checkbox" disabled={bulkBusy} checked={chosen.length===pickable.length} onChange={e=>setSelected(e.target.checked?pickable.map(t=>t.id):[])}/>Выбрать все на экране</label>}
  {layout==='board'?<>{!shown.length&&<div className={styles.emptyBoard}><span>Задач с такими условиями нет</span><Button variant="ghost" onClick={()=>{setSearch('');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks?view=open');}}>Все открытые задачи</Button></div>}<div className={styles.boardHint}><span className={styles.boardCount} role="status">{resultSummary}</span><span className={styles.dragHint}>{draggedTask?'Выберите подсвеченную колонку':'Перетаскивайте карточки между этапами или используйте «Переместить»'}</span>{completed.isError&&<Button size="small" variant="secondary" onClick={()=>void completed.refetch()}>Завершённые не загружены · повторить</Button>}</div><div ref={board} className={styles.board} role="region" tabIndex={0} aria-label="Доска по статусам">{statuses.map(key=>{const tasks=visible.filter(task=>task.status===key),allowed=!!draggedTask&&destinations(draggedTask).includes(key);return <section className={styles.column} key={key} data-status={key} data-drop-allowed={allowed} data-drop-active={dropTarget===key} data-empty={!totals[key]} aria-label={key==='open'?'К выполнению':STATUS[key]}
 onDragOver={event=>{if(allowed){event.preventDefault();event.dataTransfer.dropEffect='move';setDropTarget(key);}}} onDragLeave={event=>{if(!event.currentTarget.contains(event.relatedTarget as Node))setDropTarget(null);}} onDrop={event=>drop(event,key)}><div className={styles.columnHead}><span className={styles.statusDot}/><h2 data-ui="column-title" title={key==='done'?`Завершены за последние ${d.closed_days} дней`:undefined}>{key==='open'?'К выполнению':key==='done'?'Готово':STATUS[key]}</h2><span>{totals[key]}</span></div><ul className={styles.list}>{tasks.map(renderTask)}</ul>{!tasks.length&&<div className={styles.emptyColumn}><span>{allowed?'Отпустите карточку здесь':key==='done'?'Завершённые задачи':key==='open'?'Новых задач нет':key==='in_progress'?'Задачи в работе':'Ожидают согласования'}</span></div>}</section>;})}</div></>:<>{layout==='list'&&<div className={styles.listHeader} aria-hidden="true"><span/><span>Задача</span><span>Статус</span><span>Срок</span><span>Исполнитель</span><span>Действия</span></div>}<ul className={layout==='list'?styles.taskRows:styles.list}>{visible.map(renderTask)}</ul></>}{shown.length>visible.length&&<div className={styles.more}><Button variant="secondary" onClick={()=>setLimit(l=>l+PAGE)}>Показать ещё задачи · осталось {shown.length-visible.length}</Button></div>}</section>
 :<EmptyState title={role||source||search||status?'Задач с такими условиями нет':closed?`За ${d.closed_days} дней закрытых задач нет`:view==='overdue'?'Просроченных задач нет':'Задач с такими условиями нет'} description={closed?'Здесь появятся задачи, которые закрыли люди или правила.':'Посмотрите всю очередь или измените фильтры, чтобы спланировать следующий шаг.'} action={<div className="fat-row"><Button variant="secondary" onClick={()=>{setSearch('');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks?view=open');}}>Все открытые задачи</Button>{writable&&<Link className="fat-button fat-button-primary" href="/tasks?create=1">Создать задачу</Link>}</div>}/>}
 {(d.more||(layout==='board'&&completed.data?.more))&&<Button variant="secondary" disabled={query.isFetching||loaded>=10000} onClick={()=>setLoaded(n=>Math.min(10000,n+300))}>Загрузить ещё задачи · загружено {d.items.length} из {d.total??'очереди'}</Button>}
 {d.more&&loaded>=10000&&<p className="fat-muted">Уточните поиск или фильтры, чтобы найти задачи во всей очереди.</p>}
 <GuardedDialog side open={!!opened} onOpenChange={open=>{if(!open)setOpened(null);}} title="Карточка задачи">{opened&&<TaskDetail key={opened} id={opened}/>}</GuardedDialog>
 {closed&&<p className="fat-muted fat-footnote">Закрытые и отменённые за {d.closed_days} дней. Задачи от правил закрываются сами, когда причины больше нет: товар появился на складе, загрузка восстановилась.</p>}
 </>;}
type Template={code:string;title:string;role:string;calendar_sla_minutes:number;checklist:{key:string;label:string}[]};
// A free task, or one from a template that brings its steps and role.
function CreateTask({onCreated}:{onCreated:()=>void}){const user=useSession();const form=useForm<z.infer<typeof schema>>({resolver:zodResolver(schema),defaultValues:{title:'',role:user.roles[0],priority:'normal',due_days:2}});
 const values=useWatch({control:form.control});
 const templates=useQuery({queryKey:['task-templates'],queryFn:()=>api<{rows:Template[]}>('/task-types')});const [code,setCode]=useState(''),[created,setCreated]=useState(false);
 useEffect(()=>{if(created)onCreated()},[created,onCreated]);
 const roles=Object.entries(roleNames).filter(([role])=>user.roles.some(r=>r==='admin'||r==='head')||user.roles.includes(role));
 const usable=(templates.data?.rows??[]).filter(t=>roles.some(([role])=>role===t.role)).sort((a,b)=>a.title.localeCompare(b.title,'ru'));
 const template=usable.find(t=>t.code===code);
 const pick=(next:string)=>{setCode(next);const t=usable.find(x=>x.code===next);if(t){form.setValue('title',t.title);form.setValue('role',t.role);form.setValue('due_days',Math.max(1,Math.round(t.calendar_sla_minutes/1440)));}};
 const mutation=useMutation({mutationFn:(body:z.infer<typeof schema>)=>template?api('/task-types/'+template.code+'/create','POST',{title:body.title,due_minutes:body.due_days*1440}):api('/tasks','POST',body),onSuccess:()=>setCreated(true)});
 return <GuardedForm draft={{values,code}} busy={mutation.isPending} clean={created} error={mutation.error} unsafeCreate reviewHref="/tasks?view=open" onSubmit={form.handleSubmit(body=>mutation.mutateAsync(body))}>
  {usable.length>0&&<label>Шаблон<select value={code} onChange={e=>pick(e.target.value)}><option value="">Без шаблона</option>{usable.map(t=><option key={t.code} value={t.code}>{t.title}</option>)}</select></label>}
  {template&&<div className="fat-muted"><strong>Шаги из шаблона</strong><ol style={{margin:'4px 0 0',paddingLeft:20}}>{template.checklist.map(s=><li key={s.key}>{s.label}</li>)}</ol></div>}
  <label>Название<input {...form.register('title')} maxLength={200}/></label>{form.formState.errors.title&&<p role="alert">{form.formState.errors.title.message}</p>}
  <label>Исполнитель по роли<select {...form.register('role')}>{roles.filter(([key])=>!template||key===template.role).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
  <label>Срок, дней<input type="number" {...form.register('due_days',{valueAsNumber:true})} min={1} max={365}/></label>
  {!template&&<label>Приоритет<select {...form.register('priority')}><option value="normal">Обычный</option><option value="high">Высокий</option></select></label>}
  {mutation.error&&<ErrorState error={mutation.error}/>}<Button disabled={mutation.isPending} type="submit">Создать</Button></GuardedForm>;}
function TaskDetail({id}:{id:string}){const user=useSession();
 const query=useQuery({queryKey:['task',id],queryFn:()=>api<Detail>('/v2/tasks/'+id)});
 const change=useChange();
 if(query.isPending)return <Skeleton/>;
 if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const task=query.data;
 const transitions:Record<string,string[]>={open:['in_progress','cancelled'],in_progress:['waiting','done','cancelled'],waiting:['in_progress',...(user.permissions.includes('tasks.approve')?['done']:[]),'cancelled']};
 return <>
 {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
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
  <TaskFields task={task} writable={!task.automatic&&task.can_update&&user.permissions.includes('tasks.write')&&!['done','cancelled'].includes(task.status)}/>
  <TaskEdit key={task.id} task={task} writable={user.permissions.includes('tasks.write')} manager={user.permissions.includes('team.write')} roleName={task.role_name}/>
  {(!task.can_update||!user.permissions.includes('tasks.write'))&&<p className="fat-muted">{task.can_update?'У вас доступ только к просмотру.':'Изменять задачу может её исполнитель или руководитель.'}</p>}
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
 if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const task=query.data;
 return <>{task.context?<TaskContext context={task.context}/>:<p className="fat-muted">{task.automatic?'Задача создана автоматически. Подробности и обсуждение доступны в её карточке.':'Задача поставлена вручную. Уточнения можно оставить в обсуждении.'}</p>}<Link href={'/tasks/'+id} className="fat-button fat-button-secondary fat-more-link">Открыть задачу и обсуждение →</Link></>;
}

function TaskFields({task,writable}:{task:Detail;writable:boolean}){const [snapshot,setSnapshot]=useState<Detail|null>(null);
 return <>{writable&&<Button variant="secondary" onClick={()=>setSnapshot(task)}>Изменить название и приоритет</Button>}<GuardedDialog open={!!snapshot} onOpenChange={open=>{if(!open)setSnapshot(null)}} title="Изменить задачу">{snapshot&&<TaskFieldsEditor task={snapshot} available={writable} done={()=>setSnapshot(null)}/>}</GuardedDialog></>;
}
function TaskFieldsEditor({task,available,done}:{task:Detail;available:boolean;done:()=>void}){const client=useQueryClient();const [title,setTitle]=useState(task.title),[priority,setPriority]=useState(task.priority);
 const mutation=useMutation({mutationFn:()=>api('/v2/tasks/'+task.id+'/details','PUT',{version:task.version,title:title.trim(),priority}),onSuccess:()=>{done();for(const key of ['task','tasks-v2','day'])void client.invalidateQueries({queryKey:[key]})}});
 return <GuardedForm draft={{title,priority}} busy={mutation.isPending} error={mutation.error} reviewHref={'/tasks/'+task.id} className={styles.edit} onSubmit={e=>{e.preventDefault();if(available&&title.trim().length>=3)return mutation.mutateAsync()}}><fieldset disabled={!available} style={{border:0,padding:0,minWidth:0}}><label>Название задачи<input value={title} onChange={e=>setTitle(e.target.value)} minLength={3} maxLength={200} required/></label><label>Приоритет<select value={priority} onChange={e=>setPriority(e.target.value)}><option value="normal">Обычный</option><option value="high">Высокий</option></select></label></fieldset>{!available&&<p role="status">Задача закрыта или доступ к изменению изменился. Правки сохранены в этом окне.</p>}{mutation.error&&<ErrorState error={mutation.error}/>}<Button variant="secondary" disabled={!available||mutation.isPending||title.trim().length<3||(title===task.title&&priority===task.priority)} type="submit">Сохранить задачу</Button></GuardedForm>;
}
