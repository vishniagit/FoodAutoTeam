'use client';
import {useCallback,useEffect,useState} from 'react';
import {Bell,Check,ArrowRight} from 'lucide-react';
import {api} from '../lib/api';
import {Notification,date,roleNames,User} from '../lib/types';

export function Notifications({user,navigate,onRead}:{user:User;navigate:(page:string)=>void;onRead:()=>void}){
  const [items,setItems]=useState<Notification[]>([]),[filter,setFilter]=useState('active'),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const load=useCallback(()=>api<Notification[]>('/notifications').then(setItems),[]);
  useEffect(()=>{load().catch(e=>setError(e.message));},[load,user]);
  const visible=items.filter(n=>filter==='all'||(!n.read_at&&!n.resolved_at));
  async function read(id:string){setBusy(true);try{await api('/notifications/'+id+'/read','POST');await load();onRead();}catch(e){setError(e instanceof Error?e.message:'Ошибка');}finally{setBusy(false);}}
  return <><div className="section-toolbar"><div className="tabs"><button className={`fat-control ${filter==='active'?'active':''}`} onClick={()=>setFilter('active')}>Требуют внимания <span>{items.filter(n=>!n.read_at&&!n.resolved_at).length}</span></button><button className={`fat-control ${filter==='all'?'active':''}`} onClick={()=>setFilter('all')}>Вся история</button></div><button className="fat-button fat-button-secondary secondary" onClick={()=>load().catch(e=>setError(e.message))}>Обновить</button></div>{error&&<div className="error" role="alert">{error}</div>}<section className="panel"><div className="notification-list">{visible.map(n=><article key={n.id}><span className={'task-circle '+(n.kind.startsWith('task.')?'waiting':'')}><Bell size={18}/></span><div><strong>{n.title}{n.event_count>1&&<span className="tag gray"> ×{n.event_count}</span>}</strong><small>{roleNames[n.role]} · {date(n.created_at)}</small><div className="notification-actions"><button className="fat-button fat-button-secondary" onClick={()=>navigate(n.kind.startsWith('approval.')?'approvals':'tasks')}>Открыть {n.kind.startsWith('approval.')?'согласования':'задачи'} <ArrowRight size={13}/></button>{!n.read_at&&!n.resolved_at&&<button className="fat-button fat-button-secondary" disabled={busy} onClick={()=>read(n.id)}><Check size={13}/> Прочитано</button>}{n.read_at&&<span className="tag gray">Прочитано командой роли</span>}{n.resolved_at&&<span className="tag green">Решено</span>}</div></div></article>)}{!visible.length&&<div className="empty"><Check size={20}/> Нет уведомлений, требующих внимания</div>}</div></section><div className="panel-note">Внутренние уведомления адресованы ролям. Просрочки проверяются планировщиком по фактическому сроку в UTC; производственный календарь и внешние каналы будут подключены отдельно.</div></>;
}
