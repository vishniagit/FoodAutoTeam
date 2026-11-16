'use client';
import {taskDeadline} from '../../lib/taskDeadline';
import {useCallback,useEffect,useId,useRef,useState} from 'react';
import Link from 'next/link';
import {useInfiniteQuery,useIsMutating,useMutation,useQueryClient} from '@tanstack/react-query';
import {Activity,ArrowUpRight,Bell,Check,CheckCheck,Clock3,Inbox,ListTodo,RefreshCw,Settings2,ShieldCheck,TriangleAlert} from 'lucide-react';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {timestamp} from '../../lib/format';
import {Button,Dialog,ErrorState,Skeleton} from '../../ui';
import {useToast} from '../../ui/Toast';
import {useModuleVisibility} from './ModuleVisibility';
import {useSession} from './SessionBoundary';
import {denied,feedKey,readKey,summaryKey,useDocumentActive,useNotificationSummary,type InboxItem,type InboxPage,type InboxSummary,type NotificationCategory,type NotificationState} from './notificationInbox';
import styles from './NotificationDrawer.module.css';

const CATEGORIES:readonly [NotificationCategory,string][]=[['all','Все типы'],['tasks','Задачи'],['approvals','Согласования'],['events','События']];
const instant=(value:string)=>new Date(/[Zz]|[+-]\d\d:\d\d$/.test(value)?value:value+'Z');
const day=(value:string)=>new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Moscow',year:'numeric',month:'2-digit',day:'2-digit'}).format(instant(value));
const repeats=(count:number)=>`Повторилось ${count} ${count%100>=11&&count%100<=14?'раз':count%10>=2&&count%10<=4?'раза':'раз'}`;
function dayGroups(items:InboxItem[],asOf:string){
 const today=day(asOf),yesterday=day(new Date(instant(asOf).getTime()-86400000).toISOString());
 const groups:{title:string;items:InboxItem[]}[]=[{title:'Сегодня',items:[]},{title:'Вчера',items:[]},{title:'Ранее',items:[]}];
 for(const item of items){const when=day(item.last_event_at);groups[when===today?0:when===yesterday?1:2].items.push(item)}
 return groups.filter(group=>group.items.length);
}

export function NotificationBell({open,onClick}:{open:boolean;onClick:()=>void}){
 const user=useSession(),summary=useNotificationSummary(),id=useId(),count=denied(summary.error)?undefined:summary.data?.unread_count;
 if(!user.permissions.includes('notifications.read'))return null;
 return <Button className={styles.bell} variant="secondary" aria-label="Уведомления" aria-describedby={id} aria-expanded={open} aria-haspopup="dialog" onClick={onClick}>
  <Bell size={18} aria-hidden="true"/>{count!==undefined&&count>0&&<span className={styles.badge} data-ui="notification-badge" aria-hidden="true">{count>99?'99+':count}</span>}
  <span className="fat-sr" id={id}>{count===undefined?'Счётчик уведомлений пока недоступен':'Непрочитанных: '+count}</span>
 </Button>;
}

export function NotificationDrawer({open,onOpenChange}:{open:boolean;onOpenChange:(value:boolean)=>void}){
 const user=useSession();
 if(!user.permissions.includes('notifications.read'))return null;
 return <DrawerContents key={sessionScope(user)} open={open} onOpenChange={onOpenChange}/>;
}

function DrawerContents({open,onOpenChange}:{open:boolean;onOpenChange:(value:boolean)=>void}){
 const user=useSession(),scope=sessionScope(user),cache=useQueryClient(),toast=useToast(),{visible}=useModuleVisibility();
 const [state,setState]=useState<NotificationState>('unread'),[category,setCategory]=useState<NotificationCategory>('all');
 const [readError,setReadError]=useState<Error|null>(null),lock=useRef(false),alive=useRef(true),positions=useRef<Record<string,number>>({});
 const tabId=useId(),active=useDocumentActive(),summary=useNotificationSummary(false),reading=useIsMutating({mutationKey:readKey(scope)})>0;
 const currentView=state+':'+category;
 useEffect(()=>{alive.current=true;return()=>{alive.current=false}},[]);
 const query=useInfiniteQuery({queryKey:[...feedKey(scope),state,category],initialPageParam:null as string|null,
  queryFn:({pageParam,signal})=>{const params=new URLSearchParams({state,category,limit:'25'});if(pageParam)params.set('cursor',pageParam);return api<InboxPage>('/notifications/inbox?'+params,'GET',undefined,{signal})},
  getNextPageParam:last=>last.has_more&&last.next_cursor?last.next_cursor:undefined,
  enabled:open,staleTime:0,refetchInterval:open&&active&&!reading?15000:false,refetchIntervalInBackground:false,refetchOnWindowFocus:false,refetchOnReconnect:open&&active?'always':false});
 useEffect(()=>{if(!open)void cache.cancelQueries({queryKey:feedKey(scope)})},[open,cache,scope]);
 const listRef=useCallback((node:HTMLDivElement|null)=>{if(node)node.scrollTop=positions.current[currentView]??0},[currentView]);
 const read=useMutation({mutationKey:readKey(scope),mutationFn:async(items:InboxItem[])=>{
  // The observed event count is a receipt, not a guess at the current count.
  // Cancel older fetches before accepting the server's resulting total.
  for(let offset=0;offset<items.length;offset+=100){
   const chunk=items.slice(offset,offset+100);
   await Promise.all([cache.cancelQueries({queryKey:summaryKey(scope)}),cache.cancelQueries({queryKey:feedKey(scope)})]);
   if(!alive.current||sessionScope(user)!==scope)return;
   const result=await api<{ok:true;unread_count:number}>('/notifications/inbox/read','POST',{items:chunk.map(item=>({id:item.id,seen_event_count:item.event_count}))});
   if(!alive.current)return;
   cache.setQueryData<InboxSummary>(summaryKey(scope),{unread_count:result.unread_count});
  }
 },onSuccess:()=>{if(alive.current)return cache.invalidateQueries({queryKey:feedKey(scope)})},
 onError:(error:Error)=>{if(!alive.current)return;setReadError(error);void cache.invalidateQueries({queryKey:feedKey(scope)});toast({tone:'error',text:'Не удалось отметить уведомления прочитанными. Переход к объекту остаётся доступен.'})}});
 const mark=async(items:InboxItem[])=>{
  if(lock.current||!items.length||!user.permissions.includes('notifications.read')||sessionScope(user)!==scope)return;
  lock.current=true;setReadError(null);
  try{await read.mutateAsync(items)}catch{/* Keep the server state and the explicit error. */}finally{lock.current=false}
 };
 const restricted=denied(query.error)||denied(readError),pages=restricted?[]:query.data?.pages??[],seenIds=new Set<string>();
 const items=pages.flatMap(page=>page.items).filter(item=>{if(seenIds.has(item.id))return false;seenIds.add(item.id);return state==='all'||item.unread});
 const unread=items.filter(item=>item.unread),count=denied(summary.error)?undefined:summary.data?.unread_count;
 const asOf=pages[0]?.as_of??new Date().toISOString();
 const navigate=(item:InboxItem)=>{if(!item.href||!visible(item.href))return;onOpenChange(false);if(item.unread)void mark([item])};
 const setTab=(value:NotificationState)=>{setState(value);setReadError(null)};
 const setFilter=(value:NotificationCategory)=>{setCategory(value);setReadError(null)};
 return <Dialog side className={styles.drawer} open={open} onOpenChange={onOpenChange} title="Уведомления" description="Личные уведомления о задачах, согласованиях и событиях. Закрытие панели не отмечает их прочитанными.">
  <div className={styles.workspace} data-ui="notification-drawer">
   <div className={styles.header}>
    <div className={styles.intro}><p>{count===undefined?'Задачи, решения и события команды':count===0?'Всё прочитано':`Непрочитанных: ${count}`}</p>
     {visible('/settings/notifications')&&<Link className={styles.settings} aria-label="Настройки уведомлений" href="/settings/notifications" onClick={()=>onOpenChange(false)}><Settings2 size={16} aria-hidden="true"/><span>Настройки</span><span className="fat-sr"> уведомлений</span></Link>}
    </div>
    <div className={styles.tabs} role="tablist" aria-label="Список уведомлений" onKeyDown={event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const next=event.key==='Home'?'unread':event.key==='End'?'all':state==='all'?'unread':'all';setTab(next);document.getElementById(tabId+'-'+next)?.focus()}}>{([['unread','Непрочитанные'],['all','Все']] as const).map(([value,label])=><button key={value} type="button" role="tab" id={tabId+'-'+value} tabIndex={state===value?0:-1} aria-controls={tabId+'-panel'} aria-selected={state===value} onClick={()=>setTab(value)}>{label}{value==='unread'&&count!==undefined&&<span aria-hidden="true">{count>99?'99+':count}</span>}</button>)}</div>
    <div className={styles.categories} role="group" aria-label="Тип уведомлений">{CATEGORIES.map(([value,label])=><button key={value} type="button" aria-pressed={category===value} onClick={()=>setFilter(value)}>{label}</button>)}</div>
    <div className={styles.tools}><Button type="button" variant="ghost" size="small" disabled={!unread.length||read.isPending} onClick={()=>void mark(unread)}><CheckCheck size={16} aria-hidden="true"/>Прочитать показанные</Button>
     <Button type="button" variant="ghost" size="small" aria-label="Обновить уведомления" disabled={query.isFetching} onClick={()=>void query.refetch()}><RefreshCw size={16} className={query.isFetching?styles.refreshing:undefined} aria-hidden="true"/></Button>
    </div>
   </div>
   <div className={styles.list} ref={listRef} onScroll={event=>{positions.current[currentView]=event.currentTarget.scrollTop}} data-ui="notification-list" role="tabpanel" id={tabId+'-panel'} aria-labelledby={tabId+'-'+state} tabIndex={0}>
    {readError&&<div className={styles.error}><ErrorState error={readError}/><p>Неподтверждённые отметки не применены. Обновите список или повторите отметку нужных уведомлений.</p></div>}
    {query.isPending?<div className={styles.loading}><Skeleton label="Загрузка уведомлений" lines={6}/></div>:<>
     {query.error&&<div className={styles.error}><ErrorState error={query.error} retry={()=>void query.refetch()}/></div>}
     {!query.error&&!restricted&&!items.length&&<div className={styles.empty}><span className={styles.emptyIcon}>{state==='unread'?<CheckCheck size={30} aria-hidden="true"/>:<Inbox size={30} aria-hidden="true"/>}</span><h2>{state==='unread'?'Новых уведомлений пока нет':'Уведомлений пока нет'}</h2><p>{category==='all'?'Здесь появятся сообщения по вашим задачам, согласованиям и событиям.':'По выбранному типу сообщений пока нет. Попробуйте все типы уведомлений.'}</p>{state==='unread'&&<Button variant="secondary" onClick={()=>setTab('all')}>Посмотреть все уведомления</Button>}</div>}
     {dayGroups(items,asOf).map(group=><section className={styles.group} key={group.title} aria-label={group.title}><h2>{group.title}<span>{group.items.length}</span></h2><div className={styles.cards}>{group.items.map(item=><NotificationCard key={item.id} item={item} disabled={read.isPending} visible={item.href?visible(item.href):true} navigate={()=>navigate(item)} mark={()=>void mark([item])}/>)}</div></section>)}
     {!restricted&&query.hasNextPage&&<div className={styles.more}><Button variant="secondary" disabled={query.isFetchingNextPage} onClick={()=>void query.fetchNextPage()}>{query.isFetchingNextPage?'Загружаем…':'Показать ещё'}</Button></div>}
     {!!items.length&&<p className={styles.footer}>{read.isPending?'Сохраняем отметки…':query.isFetching?'Обновляем список…':'Обновляется автоматически, пока окно активно'}</p>}
    </>}
   </div>
  </div>
 </Dialog>;
}

function NotificationCard({item,disabled,visible,navigate,mark}:{item:InboxItem;disabled:boolean;visible:boolean;navigate:()=>void;mark:()=>void}){
 const taskLink=item.category==='tasks'&&(item.href?.startsWith('/tasks/')??false);
 const Icon=item.priority==='critical'?TriangleAlert:item.category==='approvals'?ShieldCheck:item.category==='tasks'?ListTodo:Activity;
 return <article className={styles.card} data-ui="notification-card" data-notification-id={item.id} data-priority={item.priority} data-unread={item.unread||undefined}>
  <span className={styles.icon}><Icon size={19} aria-hidden="true"/></span><div className={styles.cardBody}>
   <div className={styles.cardHeading}><h3>{item.title}</h3>{item.unread&&<span className={styles.unreadDot} title="Непрочитанное"><span className="fat-sr">Непрочитанное</span></span>}</div>
   {item.description&&<p className={styles.description}>{item.description}</p>}
   {item.object_label&&!item.title.includes(item.object_label)&&<p className={styles.object}>{item.object_label}</p>}
   <div className={styles.meta}>{item.role_label&&<span>{item.role_label}</span>}<time dateTime={item.last_event_at} title={timestamp(item.last_event_at)}>{timestamp(item.last_event_at)}</time>{item.event_count>1&&<span className={styles.repeated}>{repeats(item.event_count)}</span>}</div>
   {(item.status_label||item.due_at||taskLink)&&<div className={styles.context}>{item.status_label&&<span className={styles.status}>{item.status_label}</span>}{(item.due_at||taskLink)&&<span><Clock3 size={13} aria-hidden="true"/>Срок: <time dateTime={item.due_at??undefined}>{taskDeadline(item.due_at)}</time></span>}</div>}
   <div className={styles.cardActions}>
    {item.href&&(visible?<Link className={styles.open} href={item.href} onClick={navigate}>{item.action_label??'Открыть'}<ArrowUpRight size={14} aria-hidden="true"/></Link>:<span className={styles.hidden} aria-disabled="true">Модуль скрыт в настройках команды</span>)}
    {item.unread&&<button className={styles.read} type="button" disabled={disabled} aria-label={'Отметить прочитанным: '+item.title} title="Отметить прочитанным" onClick={mark}><Check size={17} aria-hidden="true"/></button>}
   </div>
  </div>
 </article>;
}
