"use client";
import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {type User,roleNames} from '../lib/types';
import styles from './PagedCatalogPicker.module.css';

export type EmployeeOption={id:string;name:string;roles:string[];active:boolean;version:number;is_self:boolean;selectable:boolean};
export type EmployeeSelection={id:string;name?:string;version?:number};
type Props={user:User;role:string;value:EmployeeSelection|null;onChange:(value:EmployeeOption|null)=>void;label:string;scopeKey?:string;disabled?:boolean};
type Page={items:EmployeeOption[];has_more:boolean;next_cursor:string|null};
const scopeOf=(user:User)=>JSON.stringify([user.roles,user.permissions]);
const minimal=(row:EmployeeOption):EmployeeOption=>({id:row.id,name:row.name,roles:row.roles,active:row.active,version:row.version,is_self:row.is_self,selectable:row.selectable});
const errorText=(error:unknown)=>error instanceof Error?error.message:'Не удалось загрузить исполнителей';

export function PagedEmployeePicker(props:Props){
 const [identity,setIdentity]=useState({user:props.user,generation:0});
 if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <Session key={identity.generation+'|'+props.role+'|'+(props.scopeKey??props.label)+'|'+scopeOf(props.user)} {...props}/>;
}
function Session({user,role,value,onChange,label,disabled=false}:Props){
 const [query,setQuery]=useState(''),[search,setSearch]=useState(''),[cursor,setCursor]=useState<string|null>(null),[previous,setPrevious]=useState<(string|null)[]>([]),[revision,setRevision]=useState(0);
 const alive=useRef(false),latestDisabled=useRef(disabled),scope=scopeOf(user);
 useLayoutEffect(()=>{latestDisabled.current=disabled;},[disabled]);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const current=useCallback(()=>alive.current&&user.permissions.includes('team.read')&&scopeOf(user)===scope,[user,scope]);
 if(!user.permissions.includes('team.read'))return <p>Нет доступа к выбору исполнителя.</p>;
 if(!role)return <p>Сначала выберите роль задачи.</p>;
 const params=new URLSearchParams({role,limit:'25'});if(search)params.set('q',search);if(cursor)params.set('cursor',cursor);
 function restart(){setCursor(null);setPrevious([]);setRevision(value=>value+1);}
 function select(row:EmployeeOption|null){if(!latestDisabled.current&&current()&&(!row||row.selectable))onChange(row?minimal(row):null);}
 return <section className={styles.picker} aria-label={label}><h3 className={styles.heading}>{label}</h3><p>Роль задачи: {roleNames[role]??role}. Сервер проверит доступность исполнителя при назначении.</p>
  <form className={styles.search} onSubmit={e=>{e.preventDefault();if(disabled)return;setSearch(query.trim());restart();}}><label>Поиск исполнителя<input maxLength={120} disabled={disabled} value={query} onChange={e=>setQuery(e.target.value)} placeholder="Имя исполнителя"/></label><button className="fat-button fat-button-secondary secondary" type="submit" disabled={disabled}>Найти исполнителей</button><button className="fat-button fat-button-secondary secondary" type="button" disabled={disabled} onClick={()=>{setQuery('');setSearch('');restart();}}>Начать выбор исполнителя сначала</button></form>
  {value?<Selected key={value.id+'|'+value.version} role={role} value={value} disabled={disabled} current={current} onChange={select}/>:<p>Исполнитель не выбран. Первый участник автоматически не назначается.</p>}
  <Rows key={params.toString()+'|'+revision} path={'/employee-options?'+params} value={value} disabled={disabled} current={current} onSelect={select} canBack={previous.length>0} onBack={()=>{setCursor(previous.at(-1)??null);setPrevious(value=>value.slice(0,-1));}} onNext={next=>{setPrevious(value=>[...value,cursor].slice(-20));setCursor(next);}}/>
 </section>;
}
function Selected({role,value,disabled,current,onChange}:{role:string;value:EmployeeSelection;disabled:boolean;current:()=>boolean;onChange:(value:EmployeeOption|null)=>void}){
 const [row,setRow]=useState<EmployeeOption|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0);const alive=useRef(false),sequence=useRef(0),pending=useRef(false);
 const endpoint='/employee-options/'+encodeURIComponent(value.id)+'?'+new URLSearchParams({role});
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 useEffect(()=>{let active=true;const ticket=++sequence.current;api<EmployeeOption>(endpoint).then(result=>{if(active&&current()&&ticket===sequence.current)setRow(minimal(result));}).catch(error=>{if(active&&current()&&ticket===sequence.current)setError(errorText(error));});return()=>{active=false;};},[endpoint,current,revision]);
 async function refresh(){if(disabled||pending.current||!current())return;pending.current=true;setBusy(true);setError('');const ticket=++sequence.current;try{const result=await api<EmployeeOption>(endpoint);if(alive.current&&current()&&ticket===sequence.current){const option=minimal(result);setRow(option);if(option.selectable)onChange(option);}}catch(error){if(alive.current&&current()&&ticket===sequence.current)setError(errorText(error));}finally{if(alive.current&&current()&&ticket===sequence.current){pending.current=false;setBusy(false);}}}
 return <section className={styles.selected} aria-label="Выбранный исполнитель">{error?<><p role="alert">Выбранный исполнитель недоступен: {error}</p><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||busy} onClick={()=>{setRow(null);setError('');setRevision(value=>value+1);}}>Повторить проверку исполнителя</button></>:row?<><strong>{row.name}{row.is_self?' · это вы':''}</strong><p>Текущая версия {row.version}; {row.active?'активен':'неактивен'}.</p>{value.version!==undefined&&value.version!==row.version&&<p role="status">Сведения выбранного исполнителя изменились. Новая версия не заменяет выбор автоматически.</p>}{!row.selectable&&<p role="status">Исполнитель сейчас недоступен для этой роли. Обновите назначение.</p>}<p>Выбор сохраняется вне страницы поиска.</p></>:<p role="status">Проверяем выбранного исполнителя…</p>}<div className={styles.actions}><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||busy} onClick={()=>void refresh()}>Обновить сведения исполнителя</button><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||busy} onClick={()=>current()&&onChange(null)}>Снять выбор исполнителя</button></div></section>;
}
function Rows({path,value,disabled,current,onSelect,canBack,onBack,onNext}:{path:string;value:EmployeeSelection|null;disabled:boolean;current:()=>boolean;onSelect:(row:EmployeeOption)=>void;canBack:boolean;onBack:()=>void;onNext:(cursor:string)=>void}){
 const [page,setPage]=useState<Page|null>(null),[error,setError]=useState(''),[revision,setRevision]=useState(0);
 useEffect(()=>{let active=true;api<Page>(path).then(result=>{if(active&&current())setPage(result);}).catch(error=>{if(active&&current())setError(errorText(error));});return()=>{active=false;};},[path,current,revision]);
 return <>{error&&<p role="alert">Исполнители недоступны: {error}<button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled} onClick={()=>{setError('');setRevision(value=>value+1);}}>Повторить загрузку исполнителей</button></p>}{page?<><p>Показано {Math.min(page.items.length,25)} участников на странице. Это не размер всей команды.</p><div className={styles.results}>{page.items.slice(0,25).map(row=><button type="button" className="fat-button fat-button-secondary secondary" key={row.id} disabled={disabled||!row.selectable} aria-pressed={row.id===value?.id} onClick={()=>current()&&onSelect(minimal(row))}>Выбрать исполнителя {row.name}{row.is_self?' · это вы':''}</button>)}</div>{!page.items.length&&<p>Доступные исполнители по этому поиску не найдены.</p>}<div className={styles.actions}><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||!canBack} onClick={()=>current()&&onBack()}>Предыдущие исполнители</button><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||!page.has_more||!page.next_cursor} onClick={()=>current()&&page.next_cursor&&onNext(page.next_cursor)}>Следующие исполнители</button></div></>:!error&&<p role="status">Загрузка страницы исполнителей…</p>}</>;
}
