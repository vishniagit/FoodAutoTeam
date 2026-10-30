'use client';
import {toolByPath,retainedAllowed,serviceTools} from '../../lib/retainedTools';
import '../../lib/uuid-polyfill';
import {useState,useEffect,ViewTransition,type ReactNode} from 'react';
import {QueryClientProvider,useQuery} from '@tanstack/react-query';
import Link from 'next/link';
import {Sprout,House,ListTodo,Package,Palette,TrendingUp,Truck,Wallet,Users,Settings,CalendarDays,Search,Bell,Plus,LogOut,Menu,History,PackagePlus,PanelLeftClose,PanelLeftOpen,type LucideIcon} from 'lucide-react';
const navigationIcons:Record<string,LucideIcon>={'/':House,'/tasks':ListTodo,'/tasks/calendar':CalendarDays,'/products':Package,'/content':Palette,'/products/design':Palette,'/products/new':PackagePlus,'/sales':TrendingUp,'/supply':Truck,'/finance':Wallet,'/team':Users,'/settings':Settings};
import {usePathname,useRouter,useSearchParams} from 'next/navigation';
import {api} from '../../lib/api';
import type {User} from '../../lib/types';
import {createQueryClient} from '../../lib/query';
import {SessionBoundary,useSession} from './SessionBoundary';
export {useSession} from './SessionBoundary';
import {sections,routes,routeFor,allowed,workspaceSections} from '../../lib/nav';
import {rememberPage,useRecentPages} from '../../lib/recentPages';
import {workspaceRoot} from '../../lib/navigation/registry';
import {Button,Dialog,ErrorState,EmptyState,Skeleton,useDisplayPreferences} from '../../ui';
import {QuickTaskCreate} from '../tasks/QuickTaskCreate';
import {ThemeToggle} from './ThemeToggle';
import {ToastProvider} from '../../ui/Toast';
import {ConfirmProvider} from '../../ui/Confirm';
import {HelpShortcuts} from '../../ui/HelpPreferences';
import {AssistantButton} from './Assistant';
import {WorkspaceTabs} from './WorkspaceTabs';
import {ToolDirectory} from './ToolDirectory';
import styles from './AppShell.module.css';
import {WorkspaceSidebar} from './WorkspaceSidebar';
import {primaryNavigationActive,workspaceNavigation} from '../../lib/workspaceNavigation';
import {WorkspaceNavigationProvider} from '../../ui/WorkspaceNavigationContext';
import {PageTools,PageOptions} from '../../ui/PageTools';
import {pageHelp} from '../../lib/contextHelp';
import {getPageGuide} from '../../lib/pageGuides';
import {notificationHref} from '../../lib/notificationHref';
const VIEW_DEFAULTS={compact:true,rail:false};
import {DensityContext} from '../../ui/Density';
import {timestamp} from '../../lib/format';
import {SearchInput} from '../../ui/SearchInput';
import {textMatches} from '../../lib/textSearch';
import {ModuleVisibilityProvider,HiddenModule,useModuleVisibility} from './ModuleVisibility';
import {moduleHidden} from '../../lib/moduleVisibility';
export function AppShell({children}:{children:ReactNode}){const [client]=useState(createQueryClient);return <QueryClientProvider client={client}><AuthenticatedShell>{children}</AuthenticatedShell></QueryClientProvider>;}
function AuthenticatedShell({children}:{children:ReactNode}){
 const router=useRouter(),path=usePathname(),[signedOut,setSignedOut]=useState(false);
 const session=useQuery({queryKey:['session'],queryFn:({signal})=>api<User>('/me','GET',undefined,{signal}),retry:false,refetchOnWindowFocus:'always',refetchOnReconnect:'always'});
 useEffect(()=>{if((session.error as {status?:number})?.status===401)router.replace('/login?next='+encodeURIComponent(path));},[session.error,router,path]);
 if(signedOut||session.isPending)return <div className="fat fat-content"><Skeleton/></div>;
 if(session.error)return <div className="fat fat-content"><ErrorState error={session.error} retry={()=>void session.refetch()}/></div>;
 async function logout(){await api('/auth/logout','POST');setSignedOut(true);router.replace('/login');}
 return <SessionBoundary user={session.data}><ModuleVisibilityProvider><WorkspaceShell user={session.data} logout={logout}>{children}</WorkspaceShell></ModuleVisibilityProvider></SessionBoundary>;
}
function WorkspaceShell({user,logout,children}:{user:User;logout:()=>Promise<void>;children:ReactNode}){
 const {hiddenModules,visible}=useModuleVisibility();
 const canCreate=user.permissions.includes('tasks.write')&&!moduleHidden('workspace:tasks',hiddenModules);
 const path=usePathname(),params=useSearchParams(),router=useRouter(),view=useDisplayPreferences('foodautoteam:workspace-view',VIEW_DEFAULTS);const [search,setSearch]=useState(false),[more,setMore]=useState(false),[notifications,setNotifications]=useState(false),[quick,setQuick]=useState(false);
 useEffect(()=>{if('serviceWorker' in navigator)void navigator.serviceWorker.register('/sw.js').catch(()=>{});},[]);
 useEffect(()=>{const key=(event:KeyboardEvent)=>{if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();setSearch(value=>!value);}};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);},[]);
 const fromNotificationLink=params.get('notifications')==='open';
 const changeNotifications=(open:boolean)=>{setNotifications(open);if(!open&&fromNotificationLink){const next=new URLSearchParams(params);next.delete('notifications');router.replace(path+(next.size?'?'+next:''),{scroll:false})}};
 const pageHref=path+(params.size?'?'+params:'');
 const route=routeFor(pageHref);const tool=toolByPath(path),permitted=tool?retainedAllowed(tool,user):!route||allowed(route,user.permissions);
 const recentLabel=tool?.label??(route&&route.href===pageHref?route.label:undefined);
 useEffect(()=>{if(recentLabel&&permitted)rememberPage({href:pageHref,label:recentLabel});},[pageHref,recentLabel,permitted]);
 const currentSpace=workspaceNavigation(path,user.permissions,params,user.roles)?.id;
 const activeRoot=(currentSpace?workspaceRoot(currentSpace):undefined)??getPageGuide(path).root??[...sections,{href:'/tasks'},{href:'/'}].filter(item=>path===item.href||item.href!=='/'&&path.startsWith(item.href+'/')).sort((a,b)=>b.href.length-a.href.length)[0]?.href;
 const entries=workspaceSections(user.permissions,user.roles,hiddenModules);
 const rail=view.values.rail;
 const nav=(item:{href:string;label:string})=>{const space=workspaceNavigation(item.href,user.permissions)?.id;const Icon=navigationIcons[item.href.split('?')[0]]??navigationIcons[space==='new-products'?'/products/new':'/'+space];return <Link className="fat-nav-link" key={item.href} href={item.href} aria-label={rail?item.label:undefined} title={rail?item.label:undefined} aria-current={(item.href==='/'||item.href.startsWith('/tasks')?primaryNavigationActive(item.href,path,params):activeRoot===item.href||space===currentSpace)?'page':undefined}>{Icon&&<Icon size={19} aria-hidden="true"/>}<span>{item.label}</span></Link>;};
 const pinned=<nav aria-label="Личное пространство">{nav({href:'/',label:'Главная'})}{user.permissions.includes('tasks.read')&&<>{visible('/tasks?scope=mine')&&nav({href:'/tasks?scope=mine',label:'Мои задачи'})}{visible('/tasks/calendar')&&nav({href:'/tasks/calendar',label:'Календарь'})}</>}</nav>;
 const sectionLabel=currentSpace==='home'?'Главная':workspaceNavigation(path,user.permissions,params,user.roles)?.label??'FoodAutoTeam';
 return <ToastProvider><ConfirmProvider><HelpShortcuts/><DensityContext.Provider value={view.values.compact?'compact':'comfortable'}><div className={'fat fat-shell '+styles.shell} data-ui="app-shell" data-density={view.values.compact?'compact':'comfortable'} data-rail={rail||undefined}>
  <a className="fat-button fat-button-secondary fat-skip-link" href="#fat-main">К содержимому</a>
  <aside className="fat-sidebar" style={{viewTransitionName:'fat-sidebar'}}><Link href="/" className="fat-brand" aria-label={rail?'FoodAutoTeam — главная':undefined}><Sprout size={25} aria-hidden="true"/><span>FoodAutoTeam</span></Link><div className="fat-workspace-label"><span className="fat-workspace-avatar">FT</span><div><strong>Продуктовая команда</strong>{user.demo&&<small className={styles.demo}>Демо</small>}</div></div>
   {pinned}<div className="fat-sidebar-scroll"><nav aria-label="Разделы"><WorkspaceSidebar key={path} path={path} permissions={user.permissions} roles={user.roles} entries={entries} rail={rail}/></nav></div><footer><Button variant="ghost" className="fat-rail-toggle" aria-label={rail?'Развернуть панель':'Свернуть панель'} title={rail?'Развернуть панель':'Свернуть панель'} onClick={()=>view.setOption('rail',!rail)}>{rail?<PanelLeftOpen size={17} aria-hidden="true"/>:<PanelLeftClose size={17} aria-hidden="true"/>}<span>Свернуть панель</span></Button><Button variant="secondary" onClick={()=>void logout()} aria-label={rail?'Выйти':undefined} title={rail?'Выйти':undefined}><LogOut size={17} aria-hidden="true"/><span>Выйти</span></Button></footer>
  </aside>
  <div className="fat-main"><header className="fat-topbar" style={{viewTransitionName:'fat-topbar'}}><Link href="/" className={styles.mobileBrand} aria-label="FoodAutoTeam — главная"><Sprout size={24} aria-hidden="true"/></Link>{currentSpace!=='home'&&<span className={styles.section}>{sectionLabel}</span>}
   <button type="button" className={styles.search} aria-label="Поиск Ctrl K" aria-keyshortcuts="Control+k Meta+k" onClick={()=>setSearch(true)}><Search size={18} aria-hidden="true"/><span>Найти товар, задачу, раздел…</span><kbd>Ctrl K</kbd></button>
   <nav aria-label="Действия">{user.roles.includes('admin')&&<AssistantButton path={pageHref}/>}{canCreate&&<Button className={styles.create} aria-label="Создать" title="Создать задачу" onClick={()=>setQuick(true)}><Plus size={17} aria-hidden="true"/><span>Создать</span></Button>}{user.permissions.includes('notifications.read')&&<Button variant="secondary" aria-label="Уведомления" onClick={()=>setNotifications(true)}><Bell size={18} aria-hidden="true"/></Button>}<span className="fat-profile" title={user.roles.map(r=>user.role_names[r]).join(', ')}>{user.role_names[user.roles[0]]}</span></nav>
  </header><main id="fat-main" className="fat-content" tabIndex={-1}>
   {permitted&&visible(pageHref)&&<PageTools path={pageHref} permissions={user.permissions}/>}
   {permitted?visible(pageHref)?<WorkspaceNavigationProvider pageHelp={pageHelp(pageHref)} pageTitle={tool||routes.some(item=>item.href===path)?getPageGuide(pageHref).title:undefined} pageActions={<PageOptions path={pageHref} compact={view.values.compact} onCompact={value=>view.setOption('compact',value)} theme={<ThemeToggle/>}/>} pageMenu={extras=><PageOptions path={pageHref} compact={view.values.compact} onCompact={value=>view.setOption('compact',value)} theme={<ThemeToggle/>}>{extras}</PageOptions>} pageTabs={<WorkspaceTabs permissions={user.permissions} roles={user.roles}/>} ><ViewTransition key={path} enter="page-enter" exit="page-exit" default="none">{children}</ViewTransition></WorkspaceNavigationProvider>:<HiddenModule/>:<ErrorState error={Object.assign(new Error('Для этого раздела нужны дополнительные права'),{status:403})}/>}
  </main></div>
  <nav className="fat-mobile" aria-label="Мобильная навигация">{nav({href:'/',label:'Главная'})}{user.permissions.includes('catalog.read')&&visible('/products')&&nav({href:'/products',label:'Товары'})}{user.permissions.includes('tasks.read')&&<>{visible('/tasks?scope=mine')&&nav({href:'/tasks?scope=mine',label:'Мои задачи'})}{visible('/tasks/calendar')&&nav({href:'/tasks/calendar',label:'Календарь'})}</>}<button className="fat-nav-button" aria-current={activeRoot&&!['/','/products'].includes(activeRoot)&&!(path==='/tasks'&&params.get('scope')==='mine')&&path!=='/tasks/calendar'?'page':undefined} onClick={()=>setMore(true)}><Menu size={19} aria-hidden="true"/><span>Ещё</span></button></nav>
  {canCreate&&<QuickTaskCreate open={quick} onOpenChange={setQuick}/>}<CommandPalette open={search} onOpenChange={setSearch}/>
  <Dialog open={more} onOpenChange={setMore} title="Разделы"><div className={styles.more} onClick={event=>{if((event.target as HTMLElement).closest('a'))setMore(false)}}>{pinned}<WorkspaceSidebar key={path} path={path} permissions={user.permissions} roles={user.roles} entries={entries} appearance="dialog" onNavigate={()=>setMore(false)}/><Button variant="secondary" onClick={()=>void logout()}><LogOut size={17} aria-hidden="true"/>Выйти</Button></div></Dialog>
  <NotificationDialog open={user.permissions.includes('notifications.read')&&(notifications||fromNotificationLink)} onOpenChange={changeNotifications}/>
 </div></DensityContext.Provider></ConfirmProvider></ToastProvider>;

}
function CommandPalette({open,onOpenChange}:{open:boolean;onOpenChange:(value:boolean)=>void}){
 const {hiddenModules,visible}=useModuleVisibility();
 const user=useSession();const [q,setQ]=useState(''),[debounced,setDebounced]=useState('');
 useEffect(()=>{const timer=setTimeout(()=>setDebounced(q.trim()),200);return()=>clearTimeout(timer);},[q]);
 const query=useQuery({queryKey:['search',debounced],queryFn:()=>api<{items:{id:string;title:string;subtitle?:string;kind:string;href:string}[]}>('/v2/search?q='+encodeURIComponent(debounced)),enabled:open&&!!debounced});
 const primary=[...routes.filter(item=>['/','/tasks?scope=mine','/tasks/calendar'].includes(item.href)&&allowed(item,user.permissions,hiddenModules)),...workspaceSections(user.permissions,user.roles,hiddenModules).filter(item=>!item.href.startsWith('/tasks'))];
 const links=q.trim()?routes.filter(item=>item.href!=='/tasks'&&allowed(item,user.permissions,hiddenModules)&&textMatches(q,item.label)):primary;
 const found=(query.data?.items??[]).filter(item=>visible(item.href)),searching=q.trim()!==debounced||query.isFetching;
 const recent=useRecentPages().filter(item=>visible(item.href)).slice(0,5);
 const kindLabel=(kind:string)=>({product:'Товар',products:'Товары',sku:'Товар',task:'Задача',tasks:'Задачи','Товары':'Товары','Задачи':'Задачи'}[kind]??'Объект');
 return <Dialog open={open} onOpenChange={onOpenChange} title="Поиск по рабочему пространству" description="Введите название товара, артикул, штрихкод или задачу и выберите результат."><label>Товар, артикул, штрихкод или задача<SearchInput label="Товар, артикул, штрихкод или задача" value={q} maxLength={120} onValueChange={setQ} onKeyDown={e=>{if(e.key==='Enter'){const first=e.currentTarget.closest('[role=dialog]')?.querySelector<HTMLAnchorElement>('a[data-search-result]');first?.click();}}}/></label>{!q.trim()&&<p className="fat-muted">Начните вводить название, артикул или штрихкод, либо выберите основной раздел ниже.</p>}{searching&&<p role="status">Поиск…</p>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{!searching&&!query.error&&<p className="fat-muted" role="status">Объекты: {q.trim()?found.length:0} · разделы: {links.length}</p>}{!q.trim()&&recent.length>0&&<><h3 className="fat-search-group">Недавние</h3><ul className="fat-list fat-search-results" aria-label="Недавние страницы">{recent.map(i=><li key={i.href}><Link className="fat-result-link" data-search-result href={i.href} onClick={()=>onOpenChange(false)}><History size={14} aria-hidden="true"/> {i.label}</Link></li>)}</ul><h3 className="fat-search-group">Разделы</h3></>}<ul className="fat-list fat-search-results" aria-label="Страницы и объекты">{q.trim()&&!searching&&found.map(i=><li key={i.kind+i.id}><Link className="fat-result-link" data-search-result href={i.href} onClick={()=>onOpenChange(false)}><small>{kindLabel(i.kind)}{i.subtitle&&<> · {i.subtitle}</>}</small><br/>{i.title}</Link></li>)}{links.map(i=><li key={i.href}><Link className="fat-result-link" data-search-result href={i.href} onClick={()=>onOpenChange(false)}>{i.label}</Link></li>)}</ul><ToolDirectory user={user} query={q} onNavigate={()=>onOpenChange(false)}/>{debounced&&!searching&&!query.error&&found.length===0&&links.length===0&&!serviceTools.some(t=>retainedAllowed(t,user,hiddenModules)&&textMatches(q,t.label,t.spaceLabel))&&<EmptyState title="Ничего не найдено" description="Попробуйте другое название, артикул или штрихкод." action={<Button variant="secondary" onClick={()=>setQ('')}>Очистить поиск</Button>}/>}</Dialog>;
}
function NotificationDialog({open,onOpenChange}:{open:boolean;onOpenChange:(value:boolean)=>void}){
 const user=useSession();
 const {visible}=useModuleVisibility();
 const query=useQuery({queryKey:['notifications'],queryFn:()=>api<{id:string;title:string;kind:string;object_ref:string;created_at:string}[]>('/notifications'),enabled:open});
 return <Dialog open={open} onOpenChange={onOpenChange} title="Уведомления">{query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data.length===0?<EmptyState title="Новых уведомлений пока нет" description="Здесь появляются сообщения о событиях, требующих внимания." href={user.permissions.includes('notifications.read')&&visible('/settings/notifications')?'/settings/notifications':undefined} label="Настройки уведомлений"/>:<ul className="fat-list">{query.data.map(i=>{
  const href=notificationHref(i),body=<>{i.title}<br/><small>{timestamp(i.created_at)}</small></>;
  return <li key={i.id}>{visible(href)?<Link className="fat-result-link" href={href} onClick={()=>onOpenChange(false)}>{body}</Link>:<div>{body}<p className="fat-muted">Модуль скрыт в настройках команды</p></div>}</li>;
 })}</ul>}</Dialog>;
}
