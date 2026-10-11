"use client";
import {AdaptiveTable} from './AdaptiveTable';
import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {type Employee,type User,roleNames,date} from '../lib/types';
import {Dialog} from './Dialog';
import styles from './PagedTeamWorkspace.module.css';
type Props={user:User;onChange?:()=>Promise<void>;notify?:(message:string)=>void;revision?:number};
type Page={items:Employee[];next_cursor:string|null;has_more:boolean;as_of:string};
type Report={total:number;active:number;inactive:number;unlinked_active:number;invalid_role_profiles:number;open_tasks_visible:number;scope:string;roles:{role:string;name:string;employee_count:number;open_tasks_visible:number}[];as_of:string};
const scopeOf=(user:User)=>JSON.stringify([user.roles,user.permissions]);
const errorText=(error:unknown)=>error instanceof Error?error.message:'Не удалось загрузить сотрудников';
export function PagedTeamWorkspace(props:Props){
 const [identity,setIdentity]=useState({user:props.user,generation:0});
 if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <Session key={identity.generation+'|'+scopeOf(props.user)} {...props}/>;
}
function Session({user,onChange,notify,revision=0}:Props){
 const [query,setQuery]=useState(''),[search,setSearch]=useState(''),[role,setRole]=useState(''),[active,setActive]=useState('all'),[cursor,setCursor]=useState<string|null>(null),[previous,setPrevious]=useState<(string|null)[]>([]),[refresh,setRefresh]=useState(0);
 const [editor,setEditor]=useState<Employee|'new'|null>(null),[editorGeneration,setEditorGeneration]=useState(0),[error,setError]=useState(''),[opening,setOpening]=useState(false);
 const alive=useRef(false),sequence=useRef(0),scope=scopeOf(user);
 useLayoutEffect(()=>{const requests=sequence;alive.current=true;return()=>{alive.current=false;requests.current++;};},[]);
 const current=useCallback(()=>alive.current&&user.permissions.includes('team.read')&&scopeOf(user)===scope,[user,scope]);
 const writable=user.permissions.includes('team.write');
 const params=new URLSearchParams({limit:'25',active});if(search)params.set('q',search);if(role)params.set('role',role);if(cursor)params.set('cursor',cursor);
 function restart(){setCursor(null);setPrevious([]);}
 async function open(id:string){if(!current()||!writable)return;const ticket=++sequence.current;setOpening(true);setError('');
  try{const row=await api<Employee>('/employees-page/'+encodeURIComponent(id));if(current()&&ticket===sequence.current){setEditor(row);setEditorGeneration(value=>value+1);}}
  catch(error){if(current()&&ticket===sequence.current)setError(errorText(error));}
  finally{if(current()&&ticket===sequence.current)setOpening(false);}
 }
 function close(){sequence.current++;setOpening(false);setEditor(null);}
 async function saved(message:string){if(!current())return;close();setRefresh(value=>value+1);notify?.(message);try{await onChange?.();}catch(error){if(current())setError('Профиль сохранён. Не удалось обновить связанные данные: '+errorText(error));}}
 if(!user.permissions.includes('team.read'))return <p>Нет доступа к справочнику сотрудников.</p>;
 return <div className={styles.workspace}>
  <section className="panel"><h2>Сотрудники и роли</h2><p>Профили и нагрузка команды. Отключение сотрудника возвращает его открытые задачи в очередь роли; исполнение и назначение проверяются сервером.</p>
   <div className={styles.actions}>{writable&&<button type="button" className="primary" disabled={opening} onClick={()=>{if(current()){setError('');setEditor('new');setEditorGeneration(value=>value+1);}}}>Добавить сотрудника</button>}<button className="secondary" type="button" disabled={opening} onClick={()=>{if(current())setRefresh(value=>value+1);}}>Обновить справочник сотрудников</button></div>
   <form className={styles.filters} onSubmit={e=>{e.preventDefault();if(!current())return;setSearch(query.trim());restart();}}><label>Поиск сотрудника<input maxLength={120} value={query} onChange={e=>setQuery(e.target.value)} placeholder="Имя сотрудника"/></label><label>Роль сотрудника<select value={role} onChange={e=>{if(current()){setRole(e.target.value);restart();}}}><option value="">Все роли</option>{Object.entries(roleNames).map(([value,name])=><option value={value} key={value}>{name}</option>)}</select></label><label>Активность сотрудника<select value={active} onChange={e=>{if(current()){setActive(e.target.value);restart();}}}><option value="all">Все профили</option><option value="true">Активные</option><option value="false">Неактивные</option></select></label><button type="submit" className="secondary">Найти сотрудников</button></form>
   {error&&<p className="error" role="alert">{error}</p>}{opening&&<p role="status">Загрузка текущего профиля для редактирования…</p>}
   <Rows key={params.toString()+'|'+refresh+'|'+revision} path={'/employees-page?'+params} writable={writable} opening={opening} current={current} onEdit={id=>void open(id)} canBack={previous.length>0} onBack={()=>{setCursor(previous.at(-1)??null);setPrevious(value=>value.slice(0,-1));}} onNext={next=>{setPrevious(value=>[...value,cursor].slice(-50));setCursor(next);}}/>
  </section>
  <Summary key={'report|'+refresh+'|'+revision} current={current}/>
  {editor&&writable&&<Dialog title={editor==='new'?'Новый сотрудник':'Редактировать сотрудника'} onClose={close}><Editor key={editorGeneration} disabled={opening} row={editor==='new'?null:editor} current={current} onSaved={message=>void saved(message)} onReload={id=>void open(id)}/></Dialog>}
 </div>;
}
function Rows({path,writable,opening,current,onEdit,canBack,onBack,onNext}:{path:string;writable:boolean;opening:boolean;current:()=>boolean;onEdit:(id:string)=>void;canBack:boolean;onBack:()=>void;onNext:(cursor:string)=>void}){
 const [page,setPage]=useState<Page|null>(null),[error,setError]=useState(''),[revision,setRevision]=useState(0);
 useEffect(()=>{if(!current())return;let active=true;api<Page>(path).then(result=>{if(active&&current())setPage(result);}).catch(error=>{if(active&&current())setError(errorText(error));});return()=>{active=false;};},[path,current,revision]);
 return <>{error&&<p className="error" role="alert">Страница сотрудников недоступна: {error}<button className="secondary" type="button" onClick={()=>{setError('');setRevision(value=>value+1);}}>Повторить загрузку сотрудников</button></p>}{page?<><p className={styles.note}>Показано {Math.min(page.items.length,25)} профилей на странице. Это не общее число сотрудников. Открытые задачи — только в доступных вам ролях.</p><div className={styles.scroll}><AdaptiveTable><thead><tr><th>Сотрудник</th><th>Роли</th><th>Доступные открытые задачи</th><th>Статус</th><th>Вход</th>{writable&&<th>Действия</th>}</tr></thead><tbody>{page.items.slice(0,25).map(row=><tr key={row.id}><td>{row.name}{row.is_self&&' · Вы'}</td><td>{row.roles.length?row.roles.map(role=>roleNames[role]??'Неизвестная роль').join(', '):'Роли требуют проверки'}</td><td>{row.open_tasks}</td><td>{row.active?'Активен':'Неактивен'}</td><td>{row.linked?'Привязан':'Не привязан'}</td>{writable&&<td><button className="secondary" type="button" disabled={opening} onClick={()=>current()&&onEdit(row.id)}>Редактировать {row.name}</button></td>}</tr>)}</tbody></AdaptiveTable></div>{!page.items.length&&<p>По текущим фильтрам сотрудники не найдены.</p>}<div className={styles.actions}><button className="secondary" type="button" disabled={!canBack||opening} onClick={()=>current()&&onBack()}>Предыдущая страница сотрудников</button><button className="secondary" type="button" disabled={!page.has_more||!page.next_cursor||opening} onClick={()=>current()&&page.next_cursor&&onNext(page.next_cursor)}>Следующая страница сотрудников</button></div><small>Страница прочитана: {date(page.as_of)}. Статусы, роли и нагрузка могут измениться; страницы не являются согласованным снимком.</small></>:!error&&<p role="status">Загрузка страницы сотрудников…</p>}</>;
}
function Summary({current}:{current:()=>boolean}){
 const [report,setReport]=useState<Report|null>(null),[error,setError]=useState(''),[revision,setRevision]=useState(0);
 useEffect(()=>{if(!current())return;let active=true;api<Report>('/employees-page/report').then(value=>{if(active&&current())setReport(value);}).catch(error=>{if(active&&current())setError(errorText(error));});return()=>{active=false;};},[current,revision]);
 return <section className="panel" aria-label="Общая сводка сотрудников"><h2>Общая сводка организации</h2><p>Сводка относится ко всему справочнику организации. Поиск, роль и активность в таблице её не фильтруют. Нагрузка учитывает доступные вам открытые задачи, включая очередь без исполнителя.</p>{error&&<p className="error" role="alert">Сводка недоступна: {error}<button className="secondary" type="button" onClick={()=>{setError('');setRevision(value=>value+1);}}>Повторить загрузку сводки</button></p>}{report?<><dl className={styles.metrics}><div><dt>Всего профилей</dt><dd>{report.total}</dd></div><div><dt>Активные профили</dt><dd>{report.active}</dd></div><div><dt>Неактивные профили</dt><dd>{report.inactive}</dd></div><div><dt>Активные без привязки входа</dt><dd>{report.unlinked_active}</dd></div><div><dt>Доступные открытые задачи</dt><dd>{report.open_tasks_visible}</dd></div></dl>{report.invalid_role_profiles>0&&<p>Профили с непроверенными ролями: {report.invalid_role_profiles}.</p>}<p>Один сотрудник может иметь несколько ролей. Числа по ролям не складываются в число сотрудников; учитываются активные и неактивные профили.</p><div className={styles.scroll}><AdaptiveTable><thead><tr><th>Рабочая роль</th><th>Профили с этой ролью</th><th>Доступные открытые задачи</th></tr></thead><tbody>{report.roles.slice(0,9).map(row=><tr key={row.role}><td>{roleNames[row.role]??'Неизвестная роль'}</td><td>{row.employee_count}</td><td>{row.open_tasks_visible}</td></tr>)}</tbody></AdaptiveTable></div><small>Сводка прочитана: {date(report.as_of)}.</small></>:!error&&<p role="status">Загрузка общей сводки…</p>}</section>;
}
function Editor({row,disabled,current,onSaved,onReload}:{row:Employee|null;disabled:boolean;current:()=>boolean;onSaved:(message:string)=>void;onReload:(id:string)=>void}){
 const [error,setError]=useState(''),[busy,setBusy]=useState(false);const alive=useRef(false),pending=useRef(false);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 async function save(event:React.FormEvent<HTMLFormElement>){event.preventDefault();if(disabled||pending.current||!current())return;const data=new FormData(event.currentTarget);const roles=data.getAll('roles').map(String);const name=String(data.get('name')??'').trim();
  if(!roles.length){setError('Выберите хотя бы одну рабочую роль.');return;}if(name.length<2){setError('Имя должно содержать минимум два символа.');return;}
  const subject=row?.is_self?row.subject??null:String(data.get('subject')??'').trim()||null;
  const body={name,subject,roles,...(row?{version:row.version,active:row.is_self?row.active:data.get('active')==='on'}:{})};
  pending.current=true;setBusy(true);setError('');
  try{const result=await api<{released_tasks?:number}>(row?'/employees/'+encodeURIComponent(row.id):'/employees',row?'PUT':'POST',body);if(alive.current&&current())onSaved('Сотрудник сохранён'+(result.released_tasks?'. Возвращено задач в очередь роли: '+result.released_tasks:'.'));}
  catch(error){if(alive.current&&current())setError(errorText(error));}
  finally{if(alive.current&&current()){pending.current=false;setBusy(false);}}
 }
 return <form className={styles.editor} onSubmit={save}><label>Имя сотрудника<input name="name" required minLength={2} maxLength={200} defaultValue={row?.name??''} disabled={busy||disabled}/></label><label>ID входа SSO или demo:роль<input name="subject" maxLength={200} defaultValue={row?.subject??''} disabled={busy||disabled||row?.is_self}/></label><fieldset><legend>Рабочие роли</legend><div className={styles.roles}>{Object.entries(roleNames).filter(([role])=>role!=='viewer').map(([role,name])=><label key={role}><input name="roles" type="checkbox" value={role} defaultChecked={row?.roles.includes(role)??false} disabled={busy||disabled}/>{name}</label>)}</div></fieldset>{row&&<><label className={styles.checkbox}><input name="active" type="checkbox" defaultChecked={row.active} disabled={busy||disabled||row.is_self}/>Сотрудник активен</label><p>Редактируется версия {row.version}. Обновление списка не заменяет её автоматически.</p></>}<p>Изменение ролей, активности или ID входа освобождает несовместимые открытые назначения. Изменение ID или отключение отзывает сохранённые SSO-сессии. Свой профиль нельзя отключить или отвязать от входа.</p>{!row&&<p>Создание выполняется явно. При неопределённом результате сети проверьте справочник перед повтором: повтор создания без ID входа может создать другой профиль.</p>}{error&&<p className="error" role="alert">{error}</p>}<div className={styles.actions}><button className="primary" type="submit" disabled={busy||disabled}>Сохранить сотрудника</button>{row&&<button className="secondary" type="button" disabled={busy||disabled} onClick={()=>current()&&onReload(row.id)}>Перезагрузить профиль, сбросив правки</button>}</div></form>;
}
