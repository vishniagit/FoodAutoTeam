'use client';
import {createContext,useContext,useState,useEffect,type ReactNode} from 'react';
import {QueryClientProvider,useQuery} from '@tanstack/react-query';
import Link from 'next/link';
import {usePathname,useRouter} from 'next/navigation';
import {api} from '../../lib/api';
import type {User} from '../../lib/types';
import {createQueryClient} from '../../lib/query';
import {sections,routes,routeFor,allowed} from '../../lib/nav';
import {Button,Dialog,ErrorState,Skeleton} from '../../ui';
import {timestamp} from '../../lib/format';
const SessionContext=createContext<User|null>(null);
export function useSession(){const user=useContext(SessionContext);if(!user)throw new Error('Session provider is missing');return user;}
export function AppShell({children}:{children:ReactNode}){const [client]=useState(createQueryClient);return <QueryClientProvider client={client}><AuthenticatedShell>{children}</AuthenticatedShell></QueryClientProvider>;}
function AuthenticatedShell({children}:{children:ReactNode}){
 const router=useRouter(),path=usePathname();const [search,setSearch]=useState(false),[more,setMore]=useState(false),[notifications,setNotifications]=useState(false);
 const session=useQuery({queryKey:['session'],queryFn:()=>api<User>('/me'),retry:false});
 useEffect(()=>{if((session.error as {status?:number})?.status===401)router.replace('/login?next='+encodeURIComponent(path));},[session.error,router,path]);
 useEffect(()=>{if('serviceWorker' in navigator)void navigator.serviceWorker.register('/sw.js').catch(()=>{});},[]);
 useEffect(()=>{const key=(event:KeyboardEvent)=>{if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();setSearch(value=>!value);}};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);},[]);
 if(session.isPending)return <div className="fat fat-content"><Skeleton/></div>;
 if(session.error)return <div className="fat fat-content"><ErrorState error={session.error} retry={()=>void session.refetch()}/></div>;
 const user=session.data,route=routeFor(path);const permitted=!route||allowed(route,user.permissions);
 const nav=(item:{href:string;label:string})=><Link key={item.href} href={item.href} aria-current={path===item.href||item.href!=='/'&&path.startsWith(item.href+'/')?'page':undefined}>{item.label}</Link>;
 return <SessionContext.Provider value={user}><div className="fat fat-shell"><aside className="fat-sidebar"><Link href="/" className="fat-brand">FoodAutoTeam</Link><nav aria-label="Личное пространство">{nav({href:'/',label:'Мой день'})}{nav({href:'/tasks',label:'Мои задачи'})}</nav><nav aria-label="Разделы">{sections.filter(i=>allowed(i,user.permissions)).map(nav)}</nav><footer><Link href="/legacy">Старый интерфейс</Link><Button variant="secondary" onClick={async()=>{await api('/auth/logout','POST');router.replace('/login');}}>Выйти</Button></footer></aside><div className="fat-main"><header className="fat-topbar"><span>{route?.label??'Рабочее пространство'}</span><nav aria-label="Действия"><Button variant="secondary" onClick={()=>setSearch(true)}>Поиск <kbd>Ctrl K</kbd></Button>{user.permissions.includes('tasks.write')&&<Link className="fat-button fat-button-primary" href="/tasks?create=1">+ Создать</Link>}<Button variant="secondary" aria-label="Уведомления" onClick={()=>setNotifications(true)}>Уведомления</Button><span title={user.roles.map(r=>user.role_names[r]).join(', ')}>{user.role_names[user.roles[0]]}</span></nav></header>{user.demo&&<div className="fat-banner" role="status">Демо-организация · рабочие подключения ещё не перенесены в отдельную организацию</div>}<main id="fat-main" className="fat-content">{permitted?children:<ErrorState error={new Error('Для этого раздела нужны дополнительные права')}/>}</main></div><nav className="fat-mobile" aria-label="Мобильная навигация">{nav({href:'/',label:'Мой день'})}{nav({href:'/products',label:'Товары'})}{nav({href:'/tasks',label:'Задачи'})}<button onClick={()=>setSearch(true)}>Поиск</button><button onClick={()=>setMore(true)}>Ещё</button></nav><CommandPalette open={search} onOpenChange={setSearch}/><Dialog open={more} onOpenChange={setMore} title="Разделы"><ul className="fat-list">{sections.filter(i=>allowed(i,user.permissions)).map(i=><li key={i.href}><Link href={i.href} onClick={()=>setMore(false)}>{i.label}</Link></li>)}<li><Link href="/legacy">Старый интерфейс</Link></li><li><Button variant="secondary" onClick={async()=>{await api('/auth/logout','POST');router.replace('/login');}}>Выйти</Button></li></ul></Dialog><NotificationDialog open={notifications} onOpenChange={setNotifications}/></div></SessionContext.Provider>;
}
function CommandPalette({open,onOpenChange}:{open:boolean;onOpenChange:(value:boolean)=>void}){
 const user=useSession();const [q,setQ]=useState(''),[debounced,setDebounced]=useState('');
 useEffect(()=>{const timer=setTimeout(()=>setDebounced(q.trim()),200);return()=>clearTimeout(timer);},[q]);
 const query=useQuery({queryKey:['search',debounced],queryFn:()=>api<{items:{id:string;title:string;subtitle?:string;kind:string;href:string}[]}>('/v2/search?q='+encodeURIComponent(debounced)),enabled:open&&!!debounced});
 const links=routes.filter(i=>allowed(i,user.permissions)&&(!q||i.label.toLowerCase().includes(q.toLowerCase())));
 return <Dialog open={open} onOpenChange={onOpenChange} title="Поиск по рабочему пространству"><label>Товар, артикул, штрихкод или задача<input autoFocus value={q} maxLength={120} onChange={e=>setQ(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){const first=document.querySelector<HTMLAnchorElement>('.fat-search-results a');first?.click();}}}/></label>{query.isFetching&&<p role="status">Поиск…</p>}{query.error&&<ErrorState error={query.error}/>}<ul className="fat-list fat-search-results">{query.data?.items.map(i=><li key={i.kind+i.id}><Link href={i.href} onClick={()=>onOpenChange(false)}><small>{i.kind} · {i.subtitle}</small><br/>{i.title}</Link></li>)}{links.map(i=><li key={i.href}><Link href={i.href} onClick={()=>onOpenChange(false)}>{i.label}</Link></li>)}</ul>{debounced&&query.data?.items.length===0&&links.length===0&&<p>Ничего не найдено. Попробуйте название или артикул.</p>}</Dialog>;
}
function NotificationDialog({open,onOpenChange}:{open:boolean;onOpenChange:(value:boolean)=>void}){
 const query=useQuery({queryKey:['notifications'],queryFn:()=>api<{id:string;title:string;kind:string;object_ref:string;created_at:string}[]>('/notifications'),enabled:open});
 return <Dialog open={open} onOpenChange={onOpenChange} title="Уведомления">{query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error}/>:<ul className="fat-list">{query.data.map(i=><li key={i.id}><Link href={i.kind.startsWith('task.')?'/tasks/'+encodeURIComponent(i.object_ref):'/tasks'} onClick={()=>onOpenChange(false)}>{i.title}<br/><small>{timestamp(i.created_at)}</small></Link></li>)}{query.data.length===0&&<li>Новых уведомлений пока нет.</li>}</ul>}</Dialog>;
}
