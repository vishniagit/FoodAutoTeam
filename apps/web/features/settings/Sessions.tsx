'use client';
import {useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import own from './Calendar.module.css';
import {useConfirm} from '../../ui/Confirm';
type Session={id:string;kind:'oidc'|'demo';subject:string;roles:string[];expires_at:string;is_current:boolean};
type Data={scope:'own'|'tenant';can_manage_tenant:boolean;sessions:Session[]};
type Employee={id:string;name:string;subject?:string|null};
const ROLES:Record<string,string>={head:'Руководитель',product_manager:'Продакт-менеджер',analyst:'Аналитик',buyer:'Закупщик',logistician:'Логист',designer:'Дизайнер',marketplace_manager:'Менеджер маркетплейсов',finance:'Финансист',admin:'Администратор',viewer:'Наблюдатель'};
/** A person's name for a session: from the people directory by sign-in ID, or the demo role. */
export function who(s:{kind:string;subject:string;roles:string[]},people:Record<string,string>){if(s.kind==='demo')return (ROLES[s.roles[0]]??s.roles[0])+' (демо)';return people[s.subject]??s.subject;}
/** Sessions of one person together, the current one first, then by expiry. */
export function grouped(list:Session[],people:Record<string,string>){const m=new Map<string,Session[]>();for(const s of [...list].sort((a,b)=>Number(b.is_current)-Number(a.is_current)||a.expires_at.localeCompare(b.expires_at))){const k=who(s,people);m.set(k,[...(m.get(k)??[]),s]);}return [...m.entries()];}
const until=(x:string)=>new Date(x).toLocaleString('ru-RU',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'});
/** Where the account is signed in; the head sees the whole team and can end any session. */
export function Sessions(){
 const confirm=useConfirm();const user=useSession(),client=useQueryClient();const [scope,setScope]=useState<'own'|'tenant'>('own');const [note,setNote]=useState('');const pending=useRef(false);
 const run=async(action:()=>Promise<unknown>)=>{if(pending.current)return;pending.current=true;try{await action()}catch{/* Mutation retains the error for review. */}finally{pending.current=false}};
 const query=useQuery({queryKey:['sessions',scope],queryFn:()=>api<Data>('/sessions?scope='+scope)});
 const staff=useQuery({queryKey:['session-people'],enabled:user.permissions.includes('team.read'),queryFn:()=>api<Employee[]>('/employees')});
 const people=Object.fromEntries((staff.data??[]).filter(e=>e.subject).map(e=>[e.subject!,e.name]));
 const refresh=()=>void client.invalidateQueries({queryKey:['sessions']});
 const revoke=useMutation({mutationFn:(s:Session)=>api<{current_revoked:boolean}>(`/sessions/${s.kind}/${s.id}/revoke`,'POST',{}),onSuccess:r=>{if(r.current_revoked)window.location.assign(new URL('/login',window.location.origin).href);else{setNote('Сессия завершена.');refresh();}}});
 const others=useMutation({mutationFn:()=>api<{revoked_count:number}>('/sessions/revoke-own','POST',{include_current:false}),onSuccess:r=>{setNote(r.revoked_count?`Завершено других сессий: ${r.revoked_count}.`:'Других сессий не было.');refresh();}});
 const header=<EntityHeader title="Сессии входа" description="Где открыт вход в систему и до какого времени он действует"/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,groups=grouped(d.sessions,people),mine=d.sessions.filter(s=>!s.is_current).length;
 const end=async(s:Session)=>{if(!s.is_current||await confirm({title:'Завершить текущий вход?',description:'После завершения нужно будет войти заново.',confirmLabel:'Завершить',danger:true}))void run(()=>revoke.mutateAsync(s));};
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {d.can_manage_tenant&&<div className="fat-chips" role="group" aria-label="Чьи сессии"><button className="fat-control" aria-pressed={scope==='own'} onClick={()=>{setNote('');setScope('own');}}>Мои</button><button className="fat-control" aria-pressed={scope==='tenant'} onClick={()=>{setNote('');setScope('tenant');}}>Вся команда</button></div>}
  <p className="fat-muted">Сессия — открытый вход в браузере. Если телефон потерян или сотрудник ушёл, завершите его сессии: войти снова можно будет только с паролем. Время и устройство входа система не записывает, видно только, до какого момента вход действует.</p>
  {note&&<p className={own.info} role="status">{note}</p>}
  {scope==='own'&&mine>0&&<div className={own.row}><Button variant="secondary" disabled={others.isPending||revoke.isPending} onClick={async()=>{if(await confirm({title:'Завершить все ваши входы, кроме этого?',confirmLabel:'Завершить',danger:true}))void run(()=>others.mutateAsync());}}>Выйти на других устройствах · {mine}</Button></div>}
  {(revoke.error||others.error)&&<ErrorState error={(revoke.error??others.error) as Error}/>}
  {groups.length?groups.map(([name,list])=><section data-ui="panel" key={name} className={own.panel} aria-label={name}><h2>{name}</h2><ul className={own.list}>{list.map(s=><li key={s.kind+s.id}>
   <span>Действует до {until(s.expires_at)}</span>{s.is_current&&<Badge tone="success">Это вы, сейчас</Badge>}<span className={own.reason}>{s.roles.map(r=>ROLES[r]??r).join(', ')}{s.kind==='oidc'?'':' · демо-вход'}</span>
   <Button variant="secondary" disabled={others.isPending||revoke.isPending} onClick={()=>end(s)}>Завершить</Button></li>)}</ul></section>)
   :<EmptyState title="Активных сессий нет" description="Здесь появятся открытые входы."/>}
 </>;}
