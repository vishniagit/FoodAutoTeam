'use client';
import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import type {User} from '../lib/types';
import styles from './PagedCatalogPicker.module.css';

export type SupplierOption={id:string;name:string;status:string;version:number;lead_days:number;moq:number;pack_size:number};
export type SupplierSelection={id:string;name?:string;version?:number};
type Props={user:User;value:SupplierSelection|null;onChange:(value:SupplierOption|null)=>void;label:string;scopeKey?:string;disabled?:boolean;allowBlocked?:boolean};
type Page={items:SupplierOption[];has_more:boolean;next_cursor:string|null};
const scopeOf=(user:User)=>JSON.stringify([user.roles,user.permissions]);
const allowed=(user:User)=>user.permissions.some(p=>p==='suppliers.read'||p==='procurement.read');
const minimal=(row:SupplierOption):SupplierOption=>({id:row.id,name:row.name,status:row.status,version:row.version,lead_days:row.lead_days,moq:row.moq,pack_size:row.pack_size});
const message=(error:unknown)=>error instanceof Error?error.message:'Не удалось загрузить поставщиков';
export function PagedSupplierPicker(props:Props){
 const [identity,setIdentity]=useState({user:props.user,generation:0});
 if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <Session key={identity.generation+'|'+scopeOf(props.user)+'|'+(props.scopeKey??props.label)+'|'+Boolean(props.allowBlocked)} {...props}/>;
}
function Session({user,value,onChange,label,disabled=false,allowBlocked=false}:Props){
 const [query,setQuery]=useState(''),[search,setSearch]=useState(''),[cursor,setCursor]=useState<string|null>(null),[previous,setPrevious]=useState<(string|null)[]>([]),[revision,setRevision]=useState(0);
 const alive=useRef(false),latestDisabled=useRef(disabled),scope=scopeOf(user);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 useLayoutEffect(()=>{latestDisabled.current=disabled;},[disabled]);
 const current=useCallback(()=>alive.current&&allowed(user)&&scopeOf(user)===scope,[user,scope]);
 const change=useCallback((row:SupplierOption|null)=>{if(current()&&!latestDisabled.current&&(!row||allowBlocked||row.status!=='blocked'))onChange(row?minimal(row):null);},[current,onChange,allowBlocked]);
 if(!allowed(user))return <p>Нет доступа к выбору поставщика.</p>;
 const params=new URLSearchParams({limit:'25'});if(search)params.set('q',search);if(cursor)params.set('cursor',cursor);
 function restart(){setCursor(null);setPrevious([]);setRevision(old=>old+1);}
 return <section className={styles.picker} aria-label={label}><h3 className={styles.heading}>{label}</h3>
 <form className={styles.search} onSubmit={event=>{event.preventDefault();if(!current()||latestDisabled.current)return;setSearch(query.trim());restart();}}><label>Поиск поставщика<input maxLength={120} value={query} disabled={disabled} onChange={event=>setQuery(event.target.value)} placeholder="Название поставщика"/></label><button type="submit" className="fat-button fat-button-secondary secondary" disabled={disabled}>Найти поставщиков</button><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled} onClick={()=>{if(current()&&!latestDisabled.current){setQuery('');setSearch('');restart();}}}>Начать выбор поставщика сначала</button></form>
 {value?<Selected key={value.id+'|'+value.version} value={value} disabled={disabled} allowBlocked={allowBlocked} current={current} onChange={change}/>:<p>Поставщик не выбран. Первый результат не выбирается автоматически.</p>}
 <Rows key={params.toString()+'|'+revision} path={'/supplier-options?'+params} value={value} disabled={disabled} allowBlocked={allowBlocked} current={current} onSelect={change} canBack={previous.length>0} onBack={()=>{setCursor(previous.at(-1)??null);setPrevious(old=>old.slice(0,-1));}} onNext={next=>{setPrevious(old=>[...old,cursor].slice(-20));setCursor(next);}}/>
 </section>;
}
function Selected({value,disabled,allowBlocked,current,onChange}:{value:SupplierSelection;disabled:boolean;allowBlocked:boolean;current:()=>boolean;onChange:(row:SupplierOption|null)=>void}){
 const [row,setRow]=useState<SupplierOption|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0);
 const alive=useRef(false),sequence=useRef(0),pending=useRef(false);const path='/supplier-options/'+encodeURIComponent(value.id);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 useEffect(()=>{if(!current())return;let active=true;const ticket=++sequence.current;api<SupplierOption>(path).then(result=>{if(active&&current()&&ticket===sequence.current)setRow(minimal(result));}).catch(error=>{if(active&&current()&&ticket===sequence.current)setError(message(error));});return()=>{active=false;};},[path,current,revision]);
 async function refresh(){if(disabled||pending.current||!current())return;pending.current=true;setBusy(true);setError('');const ticket=++sequence.current;try{const result=await api<SupplierOption>(path);if(alive.current&&current()&&ticket===sequence.current){setRow(minimal(result));onChange(result);}}catch(error){if(alive.current&&current()&&ticket===sequence.current)setError(message(error));}finally{if(alive.current&&current()&&ticket===sequence.current){pending.current=false;setBusy(false);}}}
 return <section className={styles.selected} aria-label="Выбранный поставщик">{error?<><p role="alert">Выбранный поставщик недоступен: {error}</p><button className="fat-button fat-button-secondary secondary" type="button" disabled={disabled||busy} onClick={()=>{setError('');setRow(null);setRevision(old=>old+1);}}>Повторить проверку поставщика</button></>:row?<><strong>{row.name}</strong><p>Текущая версия {row.version}. Срок {row.lead_days} дн. · минимум {row.moq} · упаковка {row.pack_size}.</p>{row.status==='blocked'&&<p role="status">{allowBlocked?'Поставщик заблокирован. Допускается только регистрация ручного предложения; закупка не согласована.':'Поставщик заблокирован. Выберите другого поставщика.'}</p>}{value.version!==undefined&&value.version!==row.version&&<p role="status">Сведения поставщика изменились. Исходный выбор не обновляется автоматически.</p>}<p>Выбор сохраняется вне страницы поиска. Сервер проверит условия при сохранении расчёта.</p></>:<p role="status">Проверяем выбранного поставщика…</p>}<div className={styles.actions}><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||busy} onClick={()=>void refresh()}>Обновить сведения поставщика</button><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||busy} onClick={()=>onChange(null)}>Снять выбор поставщика</button></div></section>;
}
function Rows({path,value,disabled,allowBlocked,current,onSelect,canBack,onBack,onNext}:{path:string;value:SupplierSelection|null;disabled:boolean;allowBlocked:boolean;current:()=>boolean;onSelect:(row:SupplierOption)=>void;canBack:boolean;onBack:()=>void;onNext:(cursor:string)=>void}){
 const [page,setPage]=useState<Page|null>(null),[error,setError]=useState(''),[revision,setRevision]=useState(0);
 useEffect(()=>{if(!current())return;let active=true;api<Page>(path).then(result=>{if(active&&current())setPage(result);}).catch(error=>{if(active&&current())setError(message(error));});return()=>{active=false;};},[path,current,revision]);
 return <>{error&&<p role="alert">Поставщики недоступны: {error}<button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled} onClick={()=>{if(current()){setError('');setRevision(old=>old+1);}}}>Повторить загрузку поставщиков</button></p>}{page?<><p className={styles.note}>Показано {Math.min(page.items.length,25)} поставщиков на странице. Это не размер всего справочника.</p><div className={styles.results}>{page.items.slice(0,25).map(row=><button key={row.id} type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||(!allowBlocked&&row.status==='blocked')} aria-pressed={row.id===value?.id} onClick={()=>current()&&onSelect(row)}>Выбрать поставщика {row.name}</button>)}</div>{!page.items.length&&<p>По текущему поиску поставщики не найдены.</p>}<div className={styles.actions}><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||!canBack} onClick={()=>current()&&onBack()}>Предыдущие поставщики</button><button type="button" className="fat-button fat-button-secondary secondary" disabled={disabled||!page.has_more||!page.next_cursor} onClick={()=>current()&&page.next_cursor&&onNext(page.next_cursor)}>Следующие поставщики</button></div></>:!error&&<p role="status">Загрузка страницы поставщиков…</p>}</>;
}
