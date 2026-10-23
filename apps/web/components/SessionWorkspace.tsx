'use client';
import {AdaptiveTable} from './AdaptiveTable';
import {useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {User,date,roleNames} from '../lib/types';
import {Select} from '../ui';
import {ContextHelp,HelpHeading} from '../ui/ContextHelp';
type Session={id:string;kind:'demo'|'oidc';subject:string;roles:string[];expires_at:string;is_current:boolean};
type State={scope:string;can_manage_tenant:boolean;sessions:Session[]};
type Scope='own'|'tenant';
type Props={user:User;notify?:(message:string)=>void;onSignedOut?:()=>void};
export function SessionWorkspace(props:Props){
 const [identity,setIdentity]=useState({user:props.user,key:0});
 if(identity.user!==props.user)setIdentity({user:props.user,key:identity.key+1});
 return <SessionIdentity key={identity.key} {...props}/>;
}
function SessionIdentity(props:Props){
 const [requestedScope,setRequestedScope]=useState<Scope>('own');
 const manage=props.user.roles.some(role=>['head','admin'].includes(role))&&props.user.permissions.includes('team.write');
 const scope=manage?requestedScope:'own';
 return <SessionScope key={scope} {...props} manage={manage} scope={scope} onScopeChange={setRequestedScope}/>;
}
function SessionScope({notify,onSignedOut,manage,scope,onScopeChange}:Props&{manage:boolean;scope:Scope;onScopeChange:(value:Scope)=>void}){
 const [state,setState]=useState<State|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const active=useRef(false);
 useEffect(()=>{active.current=true;let pending=true;api<State>(`/sessions?scope=${scope}`).then(data=>{if(pending){if(data.scope!==scope||(scope==='tenant'&&!data.can_manage_tenant))setError('Область ответа изменилась. Обновите сессии.');else setState(data);}}).catch(e=>{if(pending)setError(e.message);});return()=>{pending=false;active.current=false;};},[scope]);
 async function revoke(url:string,body?:unknown){setBusy(true);setError('');try{const data=await api<{current_revoked:boolean}>(url,'POST',body);if(!active.current)return;if(data.current_revoked){notify?.('Сессия завершена. Войдите снова.');if(onSignedOut)onSignedOut();else window.location.reload();return;}const refreshed=await api<State>(`/sessions?scope=${scope}`);if(!active.current)return;if(refreshed.scope!==scope||(scope==='tenant'&&!refreshed.can_manage_tenant))throw new Error('Область ответа изменилась. Обновите сессии.');setState(refreshed);notify?.('Выбранные сессии завершены');}catch(e){if(active.current)setError(e instanceof Error?e.message:'Ошибка управления сессиями');}finally{if(active.current)setBusy(false);}}
 return <section className="panel">{error&&<div className="error" role="alert">{error}</div>}<div className="panel-heading"><HelpHeading as="h2" help={{id:'session-workspace.d61c0b75'}}>Активные сессии платформы</HelpHeading>{manage&&<Select label="Область" value={scope} onChange={e=>onScopeChange(e.target.value==='tenant'&&manage?'tenant':'own')}><option value="own">Мои сессии</option><option value="tenant">Команда моей организации</option></Select>}</div><p className="panel-note">Здесь завершаются cookie-сессии Slim Team. Сессии провайдера входа и Bearer-токены управляются отдельно. Данные об устройствах и времени начала входа ещё не записываются. В демо одна роль представляет общую демонстрационную учётную запись.</p><div className="actions"><button className="fat-button fat-button-secondary" disabled={busy||!state} onClick={()=>revoke('/sessions/revoke-own',{include_current:false})}>Завершить другие мои сессии</button><button className="fat-button fat-button-secondary" disabled={busy||!state} onClick={()=>revoke('/sessions/revoke-own',{include_current:true})}>Завершить все мои сессии и выйти</button></div>{!state?<p>Загрузка сессий…</p>:!state.sessions.length?<p className="empty">Активных cookie-сессий в выбранной области нет</p>:<div className="table-scroll"><AdaptiveTable><thead><tr><th>Учётная запись<ContextHelp help={{id:'session-workspace.f9bfc83a'}}/></th><th>Вход<ContextHelp help={{id:'session-workspace.07205a06'}}/></th><th>Роли<ContextHelp help={{id:'session-workspace.265068a5'}}/></th><th>Истекает<ContextHelp help={{id:'session-workspace.793c3c0c'}}/></th><th>Действие<ContextHelp help={{id:'session-workspace.4fe9c067'}}/></th></tr></thead><tbody>{state.sessions.map(session=><tr key={`${session.kind}:${session.id}`}><td>{session.subject}{session.is_current&&<span className="tag green">Текущая</span>}</td><td>{session.kind==='demo'?'Демо':'OIDC cookie'}</td><td>{session.roles.map(role=>roleNames[role]||role).join(', ')}</td><td>{date(session.expires_at)}</td><td><button className="fat-button fat-button-secondary" disabled={busy} onClick={()=>revoke(`/sessions/${session.kind}/${session.id}/revoke`)}>{session.is_current?'Завершить и выйти':'Завершить'}</button></td></tr>)}</tbody></AdaptiveTable></div>}</section>;
}
