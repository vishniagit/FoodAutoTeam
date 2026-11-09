"use client";
import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import type {User} from '../lib/types';
import styles from './PagedCatalogPicker.module.css';
import {Button,Skeleton} from '../ui';
import {SearchInput} from '../ui/SearchInput';

export type CatalogOption={id:string;code:string;name:string;version:number;status:'active'|'draft'|'archived'};
type Props={user:User;value:CatalogOption|null;onChange:(option:CatalogOption|null)=>void;label:string;disabled?:boolean};
type Page={items:CatalogOption[];has_more:boolean;next_cursor:string|null;as_of:string};
const scopeOf=(user:User)=>JSON.stringify([user.roles,user.permissions]);
const minimal=(row:CatalogOption):CatalogOption=>({id:row.id,code:row.code,name:row.name,version:row.version,status:row.status});
const statuses={draft:'Черновик',active:'Утверждён',archived:'В архиве'};
const errorText=(value:unknown)=>value instanceof Error?value.message:'Не удалось загрузить каталог';
export function PagedCatalogPicker(props:Props){
 const [identity,setIdentity]=useState({user:props.user,generation:0});
 if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <Session key={identity.generation+':'+scopeOf(props.user)} {...props}/>;
}
function Session({user,value,onChange,label,disabled=false}:Props){
 const [query,setQuery]=useState(''),[search,setSearch]=useState(''),[cursor,setCursor]=useState<string|null>(null),[previous,setPrevious]=useState<(string|null)[]>([]),[revision,setRevision]=useState(0);
 const alive=useRef(false),latestDisabled=useRef(disabled),scope=scopeOf(user);
 useLayoutEffect(()=>{latestDisabled.current=disabled;},[disabled]);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const current=useCallback(()=>alive.current&&user.permissions.includes('catalog.read')&&scopeOf(user)===scope,[user,scope]);
 if(!user.permissions.includes('catalog.read'))return <p>Нет доступа к выбору товара.</p>;
 const params=new URLSearchParams({limit:'25'});if(search)params.set('q',search);if(cursor)params.set('cursor',cursor);
 function restart(){setCursor(null);setPrevious([]);setRevision(old=>old+1);}
 function select(row:CatalogOption|null){if(!latestDisabled.current&&current())onChange(row?minimal(row):null);}
 return <section className={styles.picker} aria-label={label}><h3 className={styles.heading}>{label}</h3>
 <form className={styles.search} onSubmit={e=>{e.preventDefault();if(disabled)return;setSearch(query.trim());restart();}}><SearchInput label="Поиск товара для выбора" maxLength={120} disabled={disabled} value={query} placeholder="Название, артикул или бренд" onValueChange={setQuery}/><Button variant="secondary" aria-label="Найти товары для выбора" type="submit" disabled={disabled}>Найти</Button><Button variant="ghost" type="button" aria-label="Начать выбор товаров сначала" disabled={disabled} onClick={()=>{setQuery('');setSearch('');restart();}}>Сбросить</Button></form>
 {value?<Selected key={JSON.stringify(minimal(value))} value={value} disabled={disabled} current={current} onChange={select}/>:<p className={styles.note}>Товар не выбран. Выбор выполняется явно и сохраняется при поиске и смене страницы.</p>}
 <Rows key={params.toString()+':'+revision} path={'/catalog-page?'+params} value={value} disabled={disabled} current={current} onSelect={select} canBack={previous.length>0} onBack={()=>{setCursor(previous.at(-1)??null);setPrevious(old=>old.slice(0,-1));}} onNext={next=>{setPrevious(old=>[...old,cursor].slice(-20));setCursor(next);}}/>
 </section>;
}
function Selected({value,disabled,current,onChange}:{value:CatalogOption;disabled:boolean;current:()=>boolean;onChange:(value:CatalogOption|null)=>void}){
 const [row,setRow]=useState<CatalogOption|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0);const alive=useRef(true),sequence=useRef(0),pending=useRef(false);
 const endpoint='/catalog-options/'+encodeURIComponent(value.id);
 useEffect(()=>{alive.current=true;let active=true;const requests=sequence;const token=++requests.current;
  api<CatalogOption>(endpoint).then(result=>{if(active&&current()&&token===requests.current)setRow(minimal(result));}).catch(e=>{if(active&&current()&&token===requests.current)setError(errorText(e));});
  return()=>{active=false;alive.current=false;requests.current++;};
 },[endpoint,current,revision]);
 async function refresh(){if(disabled||pending.current||!current())return;pending.current=true;setBusy(true);setError('');const token=++sequence.current;
  try{const result=await api<CatalogOption>(endpoint);if(alive.current&&current()&&token===sequence.current){const option=minimal(result);setRow(option);onChange(option);}}
  catch(e){if(alive.current&&current()&&token===sequence.current)setError(errorText(e));}
  finally{if(alive.current&&current()&&token===sequence.current){pending.current=false;setBusy(false);}}
 }
 const changed=row&&(row.version!==value.version||row.status!==value.status||row.code!==value.code||row.name!==value.name);
 return <section className={styles.selected} aria-label="Выбранный товар">{error?<><p className="error" role="alert">Выбранный товар недоступен: {error}</p><Button type="button" variant="secondary" className="secondary" disabled={disabled||busy} onClick={()=>{setRow(null);setError('');setRevision(old=>old+1);}}>Повторить проверку выбранного товара</Button></>:row?<><strong>{row.code} · {row.name}</strong><p>Выбрана версия {value.version}. Текущая версия {row.version} · {statuses[row.status]}.</p>{changed&&<p role="status">Данные выбранного товара изменились. Текущая версия не заменяет исходный выбор автоматически.</p>}<p className={styles.note}>Выбранный товар сохраняется, даже когда отсутствует на странице поиска.</p></>:<p role="status">Проверяем выбранный товар…</p>}<div className={styles.actions}><Button type="button" variant="secondary" className="secondary" disabled={disabled||busy||!row} onClick={refresh}>Обновить выбранный товар</Button><Button type="button" variant="secondary" className="secondary" disabled={disabled||busy} onClick={()=>current()&&onChange(null)}>Снять выбор товара</Button></div></section>;
}
function Rows({path,value,disabled,current,onSelect,canBack,onBack,onNext}:{path:string;value:CatalogOption|null;disabled:boolean;current:()=>boolean;onSelect:(value:CatalogOption)=>void;canBack:boolean;onBack:()=>void;onNext:(cursor:string)=>void}){
 const [page,setPage]=useState<Page|null>(null),[error,setError]=useState(''),[revision,setRevision]=useState(0);
 useEffect(()=>{let active=true;api<Page>(path).then(result=>{if(active&&current())setPage(result);}).catch(e=>{if(active&&current())setError(errorText(e));});return()=>{active=false;};},[path,current,revision]);
 return <>{error&&<p className="error" role="alert">Каталог недоступен: {error}<Button type="button" variant="secondary" className="secondary" disabled={disabled} onClick={()=>{setError('');setRevision(old=>old+1);}}>Повторить загрузку каталога</Button></p>}{page?<><p className={styles.note}>Показано {Math.min(page.items.length,25)} товаров на странице. Это не общее число товаров.</p><div className={styles.results}>{page.items.slice(0,25).map(row=><button type="button" className={styles.option} key={row.id} disabled={disabled} aria-pressed={row.id===value?.id} title={row.code+' · '+row.name} onClick={()=>current()&&onSelect(minimal(row))}><span className="fat-sr">Выбрать {row.code} · {row.name}</span>{/* visible copy via CSS content keeps one accessible name and one text match */}<span className={styles.code} data-text={row.code} aria-hidden="true"/><span className={styles.name} data-text={row.name} aria-hidden="true"/></button>)}</div>{!page.items.length&&<p>По текущему поиску товары не найдены.</p>}<div className={styles.actions}><Button type="button" variant="ghost" size="small" disabled={disabled||!canBack} onClick={()=>current()&&onBack()}>Предыдущая страница товаров</Button><Button type="button" variant="ghost" size="small" disabled={disabled||!page.has_more||!page.next_cursor} onClick={()=>current()&&page.next_cursor&&onNext(page.next_cursor)}>Следующая страница товаров</Button></div></>:!error&&<Skeleton label="Загрузка страницы товаров" lines={2}/>}</>;
}
