'use client';
import {AdaptiveTable} from './AdaptiveTable';
import {useState} from 'react';
import {Plus,Users} from 'lucide-react';
import {api} from '../lib/api';
import {Employee,User,roleNames} from '../lib/types';
import {Dialog} from './Dialog';

export function TeamWorkspace({user,employees,onChange,notify}:{user:User;employees:Employee[];onChange:()=>Promise<void>;notify:(text:string)=>void}){
 const [editor,setEditor]=useState<Employee|'new'|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const canEdit=user.permissions.includes('team.write');
 const current=editor&&editor!=='new'?editor:null;
 async function save(event:React.FormEvent<HTMLFormElement>){
  event.preventDefault(); const data=new FormData(event.currentTarget);
  const body={name:data.get('name'),subject:data.get('subject')||null,roles:data.getAll('roles'),...(current?{version:current.version,active:data.get('active')==='on'}:{})};
  setBusy(true);setError('');
  try{await api(current?'/employees/'+current.id:'/employees',current?'PUT':'POST',body);await onChange();setEditor(null);notify('Сотрудник сохранён');}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 return <>
  <div className="info-strip"><Users size={20}/><p>Назначайте задачи сотрудникам и следите за нагрузкой. Деактивация возвращает открытые задачи в очередь роли.</p></div>
  <section className="panel employee-panel"><div className="panel-heading"><div><h2>Сотрудники</h2><p>{employees.filter(e=>e.active).length} активных · {employees.filter(e=>!e.linked&&e.active).length} ожидают привязки входа</p></div>{canEdit&&<div className="heading-actions"><button className="fat-button fat-button-primary primary" onClick={()=>{setError('');setEditor('new');}}><Plus size={16}/>Добавить сотрудника</button></div>}</div>
   <div className="table-scroll"><AdaptiveTable><thead><tr><th>Сотрудник</th><th>Роли</th><th>Открытые задачи</th><th>Статус</th><th>Вход</th>{canEdit&&<th>Действия</th>}</tr></thead><tbody>{employees.map(e=><tr key={e.id}><td>{e.name}{e.is_self&&' · Вы'}</td><td>{e.roles.map(r=>roleNames[r]).join(', ')}</td><td>{e.open_tasks}</td><td><span className={'tag '+(e.active?'green':'gray')}>{e.active?'Активен':'Неактивен'}</span></td><td>{e.linked?'Привязан':'Не привязан'}</td>{canEdit&&<td><button className="fat-button fat-button-secondary secondary" onClick={()=>{setError('');setEditor(e);}}>Редактировать</button></td>}</tr>)}</tbody></AdaptiveTable></div>
   {!employees.length&&<div className="empty">Добавьте сотрудников, чтобы назначать задачи персонально. Задачи без исполнителя остаются в очереди роли.</div>}
  </section>
  {editor&&<Dialog title={current?'Редактировать сотрудника':'Новый сотрудник'} onClose={()=>setEditor(null)}><form onSubmit={save}>
   <div className="operation-fields"><label>Имя сотрудника<input name="name" required minLength={2} maxLength={200} defaultValue={current?.name||''}/></label><label>ID входа SSO или demo:роль<input name="subject" maxLength={200} defaultValue={current?.subject||''}/><small>Необязательно. В демо можно указать demo:buyer для профиля закупщика.</small></label></div>
   <fieldset className="employee-roles"><legend>Рабочие роли</legend>{Object.entries(roleNames).filter(([r])=>r!=='viewer').map(([r,name])=><label key={r}><input type="checkbox" name="roles" value={r} defaultChecked={current?.roles.includes(r)||false}/>{name}</label>)}</fieldset>
   {current&&<label className="employee-active"><input type="checkbox" name="active" defaultChecked={current.active}/>Сотрудник активен</label>}
   <p className="field-hint">Профиль без ID входа можно назначить ответственным; исполнение будет доступно руководителю до привязки входа. Изменение ID освобождает открытые задачи и отзывает сохранённые SSO-сессии прежнего профиля.</p>
   {error&&<div className="error" role="alert">{error}</div>}<button className="fat-button fat-button-primary primary" disabled={busy} type="submit">Сохранить сотрудника</button>
  </form></Dialog>}
 </>;
}
