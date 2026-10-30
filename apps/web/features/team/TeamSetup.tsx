'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useSession} from '../workspace/AppShell';
import {Badge,Button,ErrorState,KpiRow,Skeleton} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import styles from './TeamSetup.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
import {useNotice} from '../../ui/Toast';

type Member={id:string;version:number;name:string;roles:string[];active:boolean;eligible:boolean;personal:boolean;login?:string;account_version?:number;pending?:boolean};
type Setup={can_invite:boolean;has_profile:boolean;eligible_people:number;unassigned:number;roles:{key:string;name:string}[];queues:{role:string;name:string;count:number;owners:number}[];items:Member[]};
type Invitation={id:string;version:number;setup_path:string;login:string;expires_at:string;account_version:number};

export function TeamSetup(){
 const user=useSession();
 return <TeamSetupWorkspace key={[user.tenant_id,user.id,user.demo,...user.roles].join(':')} user={user}/>;
}
function TeamSetupWorkspace({user}:{user:ReturnType<typeof useSession>}){
 const params=useSearchParams(),client=useQueryClient();
 const [open,setOpen]=useState(params?.get('setup')==='1'),[mode,setMode]=useState<'self'|'invite'>('self'),[link,setLink]=useState<Invitation|null>(null),[limit,setLimit]=useState(15),[notice,inline]=useNotice();
 const query=useQuery({queryKey:['team-setup',user.tenant_id,user.id,user.demo,user.roles],queryFn:()=>api<Setup>('/v2/team/setup'),enabled:open});
 async function refresh(){await Promise.all(['team-setup','people','day','tasks-v2','session'].map(key=>client.invalidateQueries({queryKey:[key]})))}
 const distribute=useMutation({mutationFn:()=>api<{assigned:number}>('/v2/team/setup/assign','POST',{}),onSuccess:async r=>{notice(`Назначено задач: ${r.assigned}. Уже назначенные задачи сохранены.`);await refresh()}});
 const renew=useMutation({mutationFn:(person:Member)=>api<Invitation>('/v2/team/setup/members/'+person.id+'/invitation','POST',{version:person.version,account_version:person.account_version}),onSuccess:async r=>{setLink(r);notice('Новая ссылка готова. Предыдущая больше не действует.');await refresh()},onError:()=>{void query.refetch()}});
 const d=query.data;
 if(!open)return <p className={styles.closed}><Button variant="secondary" size="small" aria-expanded={false} onClick={()=>setOpen(true)}>Настроить команду</Button><span>Личные входы сотрудников и распределение задач из очереди</span></p>;
 return <section className={styles.panel} aria-labelledby="team-setup-title" data-help-anchor><div className={styles.head}><div><HelpHeading as="h2" help={{id:'team-team-setup.dceefd9d'}} id="team-setup-title">Личные входы и распределение задач</HelpHeading><p>Подключите сотрудников, выберите роли и передайте им задачи из очереди.</p></div><Button variant="secondary" onClick={()=>setOpen(!open)} aria-expanded={open}>{open?'Свернуть':'Настроить команду'}</Button></div>
  {open&&(query.isPending?<Skeleton/>:!d?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
   {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
   <KpiRow items={[{label:'Могут получать задачи',help:{id:'team-team-setup.bf3c06e0'} as const,value:String(d.eligible_people)},{label:'Без исполнителя',help:{id:'team-team-setup.d1325b19'} as const,value:String(d.unassigned)},{label:'Ролей без сотрудника',help:{id:'team-team-setup.52b80c34'} as const,value:String(d.queues.filter(q=>!q.owners).length)}]} help={{id:'team-team-setup.block',context:responseHelpContext(d)}}/>
   {!d.can_invite?<p className={styles.notice}>Для подключения личных входов войдите под своим администратором. <Link href="/login?next=%2Fteam%2Fpeople%3Fsetup%3D1">Личный вход</Link></p>:<>
    <div className={styles.actions}>{!d.has_profile&&<Button variant="secondary" aria-pressed={mode==='self'} onClick={()=>setMode('self')}>Мой рабочий профиль</Button>}<Button variant="secondary" aria-pressed={mode==='invite'||d.has_profile} onClick={()=>setMode('invite')}>Пригласить сотрудника</Button><Button variant="secondary" onClick={()=>distribute.mutate()} disabled={distribute.isPending||!d.eligible_people||!d.unassigned}>Распределить задачи</Button></div>
    {!d.has_profile&&<div hidden={mode!=='self'}><MemberForm self roles={d.roles} currentRoles={user.roles} done={async r=>{if('assigned' in r)notice(`Рабочий профиль добавлен. Назначено задач: ${r.assigned}.`);await refresh()}}/></div>}
    <div hidden={mode!=='invite'&&!d.has_profile}><MemberForm self={false} roles={d.roles} currentRoles={user.roles} done={async r=>{if('setup_path' in r)setLink(r);await refresh()}}/></div>
   </>}
   {(distribute.error||renew.error)&&<ErrorState error={(distribute.error??renew.error) as Error}/>}
   {inline}
   {link&&<InvitationLink link={link} close={()=>setLink(null)}/>}
   {!!d.queues.length&&<details><summary>Очереди по ролям · {d.unassigned} задач</summary><ul className={styles.list}>{d.queues.map(q=><li key={q.role}><Link href={'/tasks?scope=team&role='+q.role}>{q.name} · {q.count}</Link><span>{q.owners?'Сотрудников: '+q.owners:'Некому назначить'}</span></li>)}</ul></details>}
   {!!d.items.length&&<details><summary>Входы сотрудников · {d.items.length}</summary><ul className={styles.list}>{d.items.slice(0,limit).map(p=><li key={p.id}><div><strong>{p.name}</strong>{p.login&&<small>Логин: {p.login}</small>}<Badge tone={p.eligible?'success':'neutral'}>{!p.active?'Отключён':p.pending?'Ожидает установки пароля':p.eligible?'Готов к работе':'Вход не связан'}</Badge></div>{d.can_invite&&p.pending&&p.active&&<Button variant="secondary" disabled={renew.isPending} onClick={()=>renew.mutate(p)}>Новая ссылка</Button>}</li>)}</ul>{limit<d.items.length&&<Button variant="secondary" onClick={()=>setLimit(limit+15)}>Показать ещё 15</Button>}</details>}
  </>)}
 </section>;
}

function MemberForm({self,roles,currentRoles,done}:{self:boolean;roles:Setup['roles'];currentRoles:string[];done:(result:Invitation|{assigned:number})=>Promise<void>}){
 const [id,setId]=useState(()=>crypto.randomUUID()),[name,setName]=useState(self?'Администратор':''),[login,setLogin]=useState(''),[chosen,setChosen]=useState<string[]>(self?[...new Set(['admin',...currentRoles.filter(role=>roles.some(option=>option.key===role))])]:[]);
 const save=useMutation<Invitation|{assigned:number},Error,void>({mutationFn:()=>self?api<{assigned:number}>('/v2/team/setup/self','POST',{name,roles:chosen}):api<Invitation>('/v2/team/setup/members','POST',{id,name,login,roles:chosen}),onSuccess:async r=>{await done(r);setId(crypto.randomUUID());if(!self){setName('');setLogin('');setChosen([])}}});
 return <GuardedForm className={styles.form} draft={{name,login,roles:chosen}} busy={save.isPending} error={save.error} unsafeCreate reviewHref="/team/people" onSubmit={e=>{e.preventDefault();return save.mutateAsync().then(()=>undefined)}}>
  <h3>{self?'Ваш профиль в команде':'Новый личный вход'}</h3>
  <div className={styles.fields}><label>{self?'Ваше имя':'Имя сотрудника'}<input value={name} onChange={e=>setName(e.target.value)} minLength={2} maxLength={200} required autoComplete="name"/></label>{!self&&<label>Логин сотрудника<input aria-label="Логин сотрудника" aria-describedby="team-login-hint" value={login} onChange={e=>setLogin(e.target.value)} pattern="[a-zA-Z0-9][a-zA-Z0-9._\-]{2,79}" minLength={3} maxLength={80} required autoComplete="off"/><small id="team-login-hint">Латинские буквы, цифры, точка, дефис или подчёркивание.</small></label>}</div>
  <fieldset className={styles.roles}><legend>Рабочие роли</legend>{roles.map(role=><label key={role.key}><input type="checkbox" checked={chosen.includes(role.key)} disabled={self&&role.key==='admin'} onChange={()=>setChosen(chosen.includes(role.key)?chosen.filter(r=>r!==role.key):[...chosen,role.key])}/>{role.name}</label>)}</fieldset>
  <p className={styles.hint}>{self?'Выберите роли, по которым готовы получать задачи. Собственная роль администратора сохранится.':'Сотрудник задаст пароль по одноразовой ссылке. Задачи начнут назначаться после установки пароля. Доступ к зарплатам через приглашение не выдаётся.'}</p>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!chosen.length}>{save.isPending?'Сохраняем…':self?'Добавить профиль и назначить задачи':'Создать приглашение'}</Button>
 </GuardedForm>;
}

function InvitationLink({link,close}:{link:Invitation;close:()=>void}){
 const [copied,setCopied]=useState(false),[error,setError]=useState('');
 const value=typeof window==='undefined'?'':new URL(link.setup_path,window.location.origin).href;
 return <div className={styles.invitation} data-sensitive aria-label="Одноразовое приглашение"><HelpHeading as="h3" help={{id:'team-team-setup.86facf54'}}>Приглашение для {link.login}</HelpHeading><p>Передайте ссылку сотруднику лично. Она действует до {new Date(link.expires_at).toLocaleString('ru-RU')} и сработает один раз.</p><label>Ссылка установки пароля<textarea readOnly value={value} rows={3}/></label><div className={styles.actions}><Button variant="secondary" onClick={()=>void navigator.clipboard.writeText(value).then(()=>{setCopied(true);setError('')}).catch(()=>setError('Скопируйте ссылку из поля вручную.'))}>{copied?'Скопировано':'Скопировать ссылку'}</Button><Button variant="secondary" onClick={close}>Скрыть ссылку</Button></div>{error&&<p role="status">{error}</p>}</div>;
}
