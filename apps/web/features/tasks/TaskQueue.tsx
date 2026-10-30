'use client';
import {ProductGuide} from '../products/ProductGuide';
import {useWorkspaceNavigation} from '../../ui/WorkspaceNavigationContext';
import {useEffect,useRef,useState,type DragEvent} from 'react';
import {GripVertical,CalendarDays,LayoutGrid,List,ChevronDown,ChevronUp,Columns3,Flag,UserRound,SlidersHorizontal,Circle,Zap,ListChecks,Package} from 'lucide-react';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {GuardedDialog} from '../../ui/FormGuard';
import {api} from '../../lib/api';
import {SearchInput} from '../../ui/SearchInput';
import {timestamp} from '../../lib/format';
import {Badge,Button,ErrorState,EmptyState,Skeleton,Select,ActionMenu} from '../../ui';
import {useSession} from '../workspace/AppShell';
import {TaskDetail,TaskPreview} from './TaskDetail';
import {useChange} from './useTaskChange';
import {useNotice} from '../../ui/Toast';
import {type Bucket,type Item,type Queue,VIEWS,PAGE,STATUS,URGENCY,ACTION,tone,due,taskSourceName,taskTitle} from './taskModel';
import styles from './Tasks.module.css';
export function TaskQueue(){const managedNavigation=useWorkspaceNavigation();const user=useSession(),router=useRouter(),params=useSearchParams();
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
 const [allDone,setAllDone]=useState(false),[closedAfter]=useState(()=>Date.now()-7*86400000);
 const [loaded,setLoaded]=useState(300);const [opened,setOpened]=useState<string|null>(null);
 const request=new URLSearchParams();if(closed)request.set('closed','true');if(scope==='mine')request.set('scope','mine');if(loaded>300)request.set('limit',String(loaded));
 for(const [key,value] of Object.entries({q:search.trim(),role,source,status,view:fallback==='closed'||fallback==='open'?'':fallback??'',sort:sort==='due'?'':sort}))if(value)request.set(key,value);
 const query=useQuery({queryKey:['tasks-v2',closed,scope,loaded,request.toString()],queryFn:({signal})=>api<Queue>('/v2/tasks'+(request.size?'?'+request:''),'GET',undefined,{signal}),placeholderData:previous=>previous});
 const completedRequest=new URLSearchParams(request);completedRequest.set('closed','true');completedRequest.delete('view');completedRequest.set('status','done');
 const completed=useQuery({queryKey:['tasks-v2','board-done',scope,completedRequest.toString()],queryFn:({signal})=>api<Queue>('/v2/tasks?'+completedRequest,'GET',undefined,{signal}),enabled:layout==='board'&&!closed,placeholderData:previous=>previous});
 const [selected,setSelected]=useState<string[]>([]);const [result,setResult]=useState(''),[notice,inline]=useNotice();const [limit,setLimit]=useState(PAGE);
 const set=(key:string,value:string)=>{const next=new URLSearchParams(params.toString());if(key!=='q'){if(search.trim())next.set('q',search.trim());else next.delete('q');}if(value)next.set(key,value);else next.delete(key);if(key==='view'&&(value==='closed')!==closed)next.delete('status');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks'+(next.size?'?'+next:''));};
 const change=useChange();
 useEffect(()=>{const element=board.current;if(!element)return;const measure=()=>element.style.setProperty('--board-top',Math.round(element.getBoundingClientRect().top+window.scrollY)+'px');measure();const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(measure):null;observer?.observe(element.closest('main')??element.parentElement!);window.addEventListener('resize',measure);return()=>{observer?.disconnect();window.removeEventListener('resize',measure)}},[layout,filtersOpen,closed,query.isPending]);
 if(query.isPending)return <Skeleton/>;
 if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const d=query.data,b=d.buckets;
 // Start with the complete workflow; urgency is an explicit filter.
 const view=fallback??'open';
 const words=search.toLowerCase().split(/\s+/).filter(Boolean);
 const completedRows=(completed.data?.items??[]).filter(t=>t.status==='done'),doneTotal=completed.data?.total??completedRows.length;
 const boardDone=layout==='board'&&!closed?completedRows.filter(t=>(allDone||!!t.closed_at&&Date.parse(t.closed_at)>=closedAfter)&&!d.items.some(item=>item.id===t.id)):[];
 const shown=[...d.items,...boardDone].filter(t=>(closed||view==='open'||t.bucket===view)&&(!role||t.role===role)&&(!source||t.source===source)&&(!status||t.status===status)&&words.every(w=>(t.title+' '+(t.product?.name??'')+' '+(t.product?.code??'')+' '+(t.assignee_name??'')).toLowerCase().includes(w))).sort((a,b)=>sort==='priority'?Number(b.priority==='high')-Number(a.priority==='high')||Date.parse(a.due_at)-Date.parse(b.due_at):sort==='newest'?Date.parse(b.created_at)-Date.parse(a.created_at):Date.parse(a.due_at)-Date.parse(b.due_at));
 const writable=user.permissions.includes('tasks.write');
 const statuses=closed?['done','cancelled']:['open','in_progress','waiting','done'];
 const totals=Object.fromEntries(statuses.map(key=>[key,shown.filter(task=>task.status===key).length]));
 const visible=layout==='board'?statuses.flatMap(key=>shown.filter(task=>task.status===key).slice(0,key==='done'&&allDone?Math.max(limit,doneTotal):limit)):shown.slice(0,limit);
 const pickable=visible.filter(t=>writable&&t.can_update&&(t.status==='open'||t.status==='in_progress'));
 const chosen=pickable.filter(t=>selected.includes(t.id));
 const bulk=async(status:string)=>{if(bulkLock.current||change.isPending)return;bulkLock.current=true;setBulkBusy(true);
  let ok=0,failed=0;try{for(const t of chosen.filter(t=>status!=='in_progress'||t.status==='open')){if(!alive.current)break;const controller=new AbortController();bulkAbort.current=controller;try{await api('/tasks/'+t.id,'PATCH',{version:t.version,status},{signal:controller.signal});ok++;}catch{failed++;}}
   if(!alive.current)return;
   setSelected([]);if(failed)setResult(`Изменено задач: ${ok}, не удалось: ${failed} — проверьте актуальный статус и повторите`);else notice(`Изменено задач: ${ok}`);
   await Promise.all([client.invalidateQueries({queryKey:['tasks-v2']}),client.invalidateQueries({queryKey:['task']}),client.invalidateQueries({queryKey:['day']})]);
  }finally{bulkLock.current=false;bulkAbort.current=null;if(alive.current)setBulkBusy(false);}};
 const destinations=(t:Item)=>!writable||!t.can_update?[]:({open:['in_progress'],in_progress:['waiting','done'],waiting:['in_progress',...(user.permissions.includes('tasks.approve')?['done']:[])]} as Record<string,string[]>)[t.status]??[];
 const draggedTask=shown.find(t=>t.id===dragged);
 const move=async(t:Item,target:string)=>{if(moveLock.current||bulkBusy||change.isPending||!destinations(t).includes(target))return;moveLock.current=true;setDragged(null);setDropTarget(null);setResult('');try{await change.mutateAsync({task:t,status:target});notice(`Задача «${taskTitle(t.title)}» → ${STATUS[target]}`);}catch{/* The mutation error is displayed below; a refetch restores the current status. */}finally{moveLock.current=false;}};
 const drop=(event:DragEvent<HTMLElement>,target:string)=>{event.preventDefault();const task=shown.find(t=>t.id===(dragged??event.dataTransfer.getData('text/plain')));setDragged(null);setDropTarget(null);if(task)void move(task,target);};
 const switchLayout=(next:'board'|'cards'|'list')=>{setLayout(next);const values=new URLSearchParams(params);values.set('layout',next);router.replace('/tasks?'+values,{scroll:false});};
 const viewSwitch=<div className={styles.view} role="group" aria-label="Вид задач"><button className="fat-control" aria-pressed={layout==='board'} onClick={()=>switchLayout('board')}><Columns3 size={15} aria-hidden="true"/>Доска</button><button className="fat-control" aria-pressed={layout==='list'} onClick={()=>switchLayout('list')}><List size={15} aria-hidden="true"/>Список</button><button className="fat-control" aria-pressed={layout==='cards'} onClick={()=>switchLayout('cards')}><LayoutGrid size={15} aria-hidden="true"/>Карточки</button></div>;
 const reset=()=>{setSearch('');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks?view='+ (closed?'closed':'open')+(scope==='mine'?'&scope=mine':''));};
 const renderTask=(t:Item)=>{const pick=pickable.includes(t),progress=t.progress;
  if(layout==='list')return <li key={t.id} className={styles.taskRow} data-overdue={t.bucket==='overdue'} data-selected={selected.includes(t.id)}>
   <div className={styles.rowSelect}>{pick?<input type="checkbox" disabled={bulkBusy} aria-label={'Выбрать: '+taskTitle(t.title)} checked={selected.includes(t.id)} onChange={e=>setSelected(s=>e.target.checked?[...s,t.id]:s.filter(x=>x!==t.id))}/>:<Circle size={17} aria-hidden="true"/>}</div>
   <div className={styles.taskName}><Link href={'/tasks/'+t.id+'?queue='+encodeURIComponent(params.toString())} className="fat-entity-link" title={taskTitle(t.title)} onClick={event=>{if(!event.ctrlKey&&!event.metaKey&&!event.shiftKey){event.preventDefault();setOpened(t.id);}}}>{t.priority==='high'&&<Flag size={12} aria-label="Высокий приоритет"/>}{taskTitle(t.title)}</Link>
    <div className={styles.rowMeta}>{t.product&&<Link className="fat-link" href={'/products/'+t.product.id}>{t.product.code} · {t.product.name}</Link>}<span>{taskSourceName(t.source_name)}</span></div>
    {!!progress?.total&&<div className={styles.rowProgress}><span>Чек-лист {progress.done} / {progress.total}</span><span className={styles.rowTrack} role="progressbar" aria-label={'Выполнение: '+taskTitle(t.title)} aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}><i style={{width:`${progress.done/progress.total*100}%`}}/></span>{progress.next&&<span className={styles.nextStep}>{progress.next}</span>}</div>}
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
    {pick&&<input type="checkbox" disabled={bulkBusy} aria-label={'Выбрать: '+taskTitle(t.title)} checked={selected.includes(t.id)} onChange={e=>setSelected(s=>e.target.checked?[...s,t.id]:s.filter(x=>x!==t.id))}/>}
    <span className={styles.origin} title={taskSourceName(t.source_name)}>{t.automatic?<Zap size={11} aria-hidden="true"/>:<ListChecks size={12} aria-hidden="true"/>}{taskSourceName(t.source_name)}</span>
    {t.priority==='high'&&<Flag className={styles.priorityFlag} size={13} aria-label="Высокий приоритет"/>}
    {canDrag&&<GripVertical size={14} className={styles.dragGrip} aria-label="Можно перетащить в другую колонку"/>}
   </div>
   <Link href={'/tasks/'+t.id+'?queue='+encodeURIComponent(params.toString())} className={`fat-entity-link ${styles.title}`} title={taskTitle(t.title)} draggable={false} onClick={event=>{if(!event.ctrlKey&&!event.metaKey&&!event.shiftKey){event.preventDefault();setOpened(t.id);}}}>{taskTitle(t.title)}</Link>
   {t.product&&<Link className={styles.cardProduct} href={'/products/'+t.product.id} draggable={false} title={t.product.name}><Package size={12} aria-hidden="true"/>{t.product.code} · {t.product.name}</Link>}
   {!!progress?.total&&<div className={styles.rowProgress}><span>{progress.done} / {progress.total} шагов</span><span className={styles.rowTrack} role="progressbar" aria-label={'Выполнение: '+taskTitle(t.title)} aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}><i style={{width:`${progress.done/progress.total*100}%`}}/></span>{progress.next&&<span className={styles.nextStep}>{progress.next}</span>}</div>}
   <div className={styles.cardFooter}><span className={styles.cardDate} data-overdue={!closed&&t.bucket==='overdue'} title={due(t)}><CalendarDays size={12} aria-hidden="true"/><span className="fat-sr">Срок выполнения</span><time dateTime={t.closed_at??t.due_at}>{timestamp(t.closed_at??t.due_at)}</time></span><span className={styles.cardOwner} title={t.assignee_name??t.role_name}><span className="fat-sr">Ответственный</span><span className={styles.avatar} aria-hidden="true">{t.assignee_name?t.assignee_name.trim().split(/\s+/).slice(0,2).map(w=>w[0]).join(''):<UserRound size={12}/>}</span><span>{t.assignee_name??t.role_name}</span></span></div>
   <div className={styles.cardControls}>{targets.length>0?<ActionMenu className={styles.statusSelect} label={layout==='board'?'Переместить…':t.status_name} ariaLabel={'Переместить: '+taskTitle(t.title)} disabled={change.isPending||bulkBusy} items={targets.map(key=>({key,label:STATUS[key],onSelect:()=>void move(t,key)}))}/>:<span className={styles.readonlyStatus}>{layout==='board'?'':t.status_name}</span>}<Button size="small" variant="ghost" aria-expanded={expanded.includes(t.id)} aria-controls={'task-preview-'+t.id} onClick={()=>setExpanded(ids=>ids.includes(t.id)?ids.filter(id=>id!==t.id):[...ids,t.id])}>{expanded.includes(t.id)?<ChevronUp size={12}/>:<ChevronDown size={12}/>}Детали</Button></div>
   {expanded.includes(t.id)&&<div id={'task-preview-'+t.id} className={styles.preview}><TaskPreview id={t.id}/></div>}
  </li>;};
 const resultSummary=<>{layout==='board'&&!closed?`${d.total??d.items.length} открытых`:`Найдено: ${d.total??d.items.length}`}{bulkBusy?' · обновляем задачи…':query.isFetching?' · обновляем список…':''}</>;
 return <>
 {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
 {!managedNavigation&&<div className={styles.queueTop}><div className="fat-chips" role="group" aria-label="Принадлежность задач"><button className="fat-control" aria-pressed={scope==='mine'} onClick={()=>set('scope','mine')}>Мои задачи</button><button className="fat-control" aria-pressed={scope==='team'} onClick={()=>set('scope','team')}>Задачи команды</button></div><ProductGuide section="tasks"/></div>}
 <div className={styles.urgency} role="group" aria-label="Задачи по срокам" data-help-anchor><ContextHelp help={{id:'tasks.urgency'}}/>{VIEWS.filter(v=>v.key==='open'||v.key==='closed').map(v=><button className={styles.queueTab} key={v.key} aria-pressed={view===v.key} onClick={()=>set('view',v.key)}>{v.label}{v.key==='open'&&!closed&&<span>{d.total??d.items.length}</span>}</button>)}{!closed&&URGENCY.map(({key,note})=><button key={key} className={styles.queueTab} title={note} data-urgent={key==='overdue'} aria-pressed={view===key} onClick={()=>set('view',key)}>{VIEWS.find(v=>v.key===key)?.label}<span>{b[key as Bucket]}</span></button>)}</div>
 <div className={'fat-filters '+styles.filters}>
  <div className={styles.filterBar}><label className={styles.searchLabel}>Поиск<SearchInput label="Поиск" value={search} placeholder="Найти задачу, товар или исполнителя" onValueChange={searchDraft} onClear={()=>set('q','')} onBlur={()=>{if(search.trim()!==q)set('q',search.trim());}} onKeyDown={event=>{if(event.key==='Enter')set('q',search.trim());}}/></label>
  <Button variant="secondary" aria-expanded={filtersOpen} aria-controls="task-queue-filters" onClick={()=>setFiltersOpen(value=>!value)}><SlidersHorizontal size={15} aria-hidden="true"/>Фильтры{[role,source,status].filter(Boolean).length?` · ${[role,source,status].filter(Boolean).length}`:''}</Button>{viewSwitch}
  {(role||source||search||status)&&<Button variant="secondary" onClick={reset}>Сбросить фильтры</Button>}
  </div><div id="task-queue-filters" className={styles.advanced} hidden={!filtersOpen}>
  {d.roles.length>1&&<Select label="Роль" value={role} onChange={e=>set('role',e.target.value)}><option value="">Все роли</option>{d.roles.map(r=><option key={r.key} value={r.key}>{r.name} · {r.count}</option>)}</Select>}
  <Select label="Откуда" value={source} onChange={e=>set('source',e.target.value)}><option value="">Все источники</option>{d.sources.map(s=><option key={s.key} value={s.key}>{taskSourceName(s.name)} · {s.count}</option>)}</Select>
  <Select help={{id:'tasks.status'}} label="Статус" value={status} onChange={e=>set('status',e.target.value)}><option value="">Все статусы</option>{(closed?['done','cancelled']:['open','in_progress','waiting']).map(key=><option key={key} value={key}>{STATUS[key]}</option>)}</Select>
  <Select label="Порядок" value={sort} onChange={e=>set('sort',e.target.value)}><option value="due">Сначала ближайший срок</option><option value="priority">Сначала высокий приоритет</option><option value="newest">Сначала новые</option></Select>
  </div>
 </div>
 {result&&<p className="fat-notice" role="status">{result}</p>}{inline}
 {change.error&&<ErrorState error={change.error}/>}
 {chosen.length>0&&<div className={styles.bulk}><span>Выбрано: {chosen.length}</span>{chosen.some(t=>t.status==='open')&&<Button disabled={bulkBusy||change.isPending} onClick={()=>void bulk('in_progress')}>Взять в работу</Button>}<Button variant="secondary" disabled={bulkBusy||change.isPending} onClick={()=>void bulk('cancelled')}>Отменить</Button><Button variant="secondary" disabled={bulkBusy} onClick={()=>setSelected([])}>Снять выбор</Button></div>}
 {layout!=='board'&&<p className={styles.resultCount} role="status">{resultSummary}</p>}
 {shown.length||layout==='board'?<section aria-label="Очередь задач" className={styles.queue} data-layout={layout}>
  {pickable.length>1&&<label className={styles.all}><input type="checkbox" disabled={bulkBusy} checked={chosen.length===pickable.length} onChange={e=>setSelected(e.target.checked?pickable.map(t=>t.id):[])}/>Выбрать все на экране</label>}
  {layout==='board'?<>{!shown.length&&<div className={styles.emptyBoard}><span>Задач с такими условиями нет</span><Button variant="ghost" onClick={()=>{setSearch('');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks?view=open');}}>Все открытые задачи</Button></div>}<div className={styles.boardHint}><span className={styles.boardCount} role="status">{resultSummary}</span><span className={styles.dragHint}>{draggedTask?'Выберите подсвеченную колонку':'Перетаскивайте карточки между этапами или используйте «Переместить»'}</span>{completed.isError&&<Button size="small" variant="secondary" onClick={()=>void completed.refetch()}>Завершённые не загружены · повторить</Button>}</div><div ref={board} className={styles.board} role="region" tabIndex={0} aria-label="Доска по статусам">{statuses.map(key=>{const tasks=visible.filter(task=>task.status===key),allowed=!!draggedTask&&destinations(draggedTask).includes(key);return <section className={styles.column} key={key} data-status={key} data-drop-allowed={allowed} data-drop-active={dropTarget===key} data-empty={!totals[key]} aria-label={key==='open'?'К выполнению':STATUS[key]}
 onDragOver={event=>{if(allowed){event.preventDefault();event.dataTransfer.dropEffect='move';setDropTarget(key);}}} onDragLeave={event=>{if(!event.currentTarget.contains(event.relatedTarget as Node))setDropTarget(null);}} onDrop={event=>drop(event,key)}><div className={styles.columnHead}><span className={styles.statusDot}/><h2 data-ui="column-title" title={key==='done'?`Завершены за последние ${allDone?completed.data?.closed_days??30:7} дней`:undefined}>{key==='open'?'К выполнению':key==='done'?'Готово':STATUS[key]}</h2><span>{totals[key]}</span>{key==='done'&&!closed&&<small className={styles.columnPeriod}>за {allDone?completed.data?.closed_days??30:7} дн.</small>}<ContextHelp help={{id:key==='done'?'tasks.done':'tasks.status',context:{value:totals[key],unit:'number'}}}/></div><ul className={styles.list}>{tasks.map(renderTask)}</ul>{!tasks.length&&<div className={styles.emptyColumn}><span>{allowed?'Отпустите карточку здесь':key==='done'?'Завершённые задачи':key==='open'?'Новых задач нет':key==='in_progress'?'Задачи в работе':'Ожидают согласования'}</span></div>}{key==='done'&&!closed&&doneTotal>0&&<Button className={styles.doneToggle} size="small" variant="ghost" onClick={()=>{if(!allDone&&completed.data?.more)setLoaded(value=>Math.min(10000,Math.max(value,doneTotal)));setAllDone(value=>!value)}}>{allDone?'Только за 7 дней':`Показать все ${doneTotal}`}</Button>}</section>;})}</div></>:<>{layout==='list'&&<div className={styles.listHeader} aria-hidden="true"><span/><span>Задача</span><span>Статус</span><span>Срок</span><span>Исполнитель</span><span>Действия</span></div>}<ul className={layout==='list'?styles.taskRows:styles.list}>{visible.map(renderTask)}</ul></>}</section>
 :<EmptyState title={role||source||search||status?'Задач с такими условиями нет':closed?`За ${d.closed_days} дней закрытых задач нет`:view==='overdue'?'Просроченных задач нет':'Задач с такими условиями нет'} description={closed?'Здесь появятся задачи, которые закрыли люди или правила.':'Посмотрите всю очередь или измените фильтры, чтобы спланировать следующий шаг.'} action={<div className="fat-row"><Button variant="secondary" onClick={()=>{setSearch('');setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks?view=open');}}>Все открытые задачи</Button>{writable&&<Link className="fat-button fat-button-primary" href="/tasks?create=1">Создать задачу</Link>}</div>}/>}
 {(shown.length>visible.length||d.more||(layout==='board'&&completed.data?.more))&&<div className={styles.more}><Button variant="secondary" disabled={query.isFetching||shown.length<=visible.length&&loaded>=10000} onClick={()=>{if(shown.length>visible.length)setLimit(l=>l+PAGE);else setLoaded(n=>Math.min(10000,n+300))}}>Показать ещё задачи{shown.length>visible.length?' · осталось '+(shown.length-visible.length):''}</Button></div>}
 {d.more&&loaded>=10000&&<p className="fat-muted">Уточните поиск или фильтры, чтобы найти задачи во всей очереди.</p>}
 <GuardedDialog side open={!!opened} onOpenChange={open=>{if(!open)setOpened(null);}} title="Карточка задачи">{opened&&<TaskDetail key={opened} id={opened}/>}</GuardedDialog>
 {closed&&<p className="fat-muted fat-footnote">Закрытые и отменённые за {d.closed_days} дней. Задачи от правил закрываются сами, когда причины больше нет: товар появился на складе, загрузка восстановилась.</p>}
 </>;}

import {ContextHelp} from '../../ui/ContextHelp';
