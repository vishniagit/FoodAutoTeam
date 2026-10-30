'use client';
import {useState} from 'react';
import {useInfiniteQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select} from '../../ui';
import own from './Audit.module.css';
import set from './Settings.module.css';
import {SearchInput} from '../../ui/SearchInput';
type Item={id:string;at:string;who:string;person:boolean;action:string;text:string;area:string;area_name:string;facts:string[]};
type Page={items:Item[];more:boolean;next:string|null;areas:Record<string,string>;days:number};
/** Records grouped by local day, newest first, keeping the order inside a day. */
export function byDay<T extends {at:string}>(items:T[]){const out:{day:string;items:T[]}[]=[];for(const i of items){const d=new Date(i.at).toLocaleDateString('ru-RU',{day:'numeric',month:'long',weekday:'long'});const last=out[out.length-1];if(last&&last.day===d)last.items.push(i);else out.push({day:d,items:[i]});}return out;}
/** The query string for one page of the log. */
export function params(f:{people:boolean;area:string;days:number;q:string},before?:string|null){const p=new URLSearchParams({people:String(f.people),days:String(f.days)});if(f.area)p.set('area',f.area);if(f.q.trim())p.set('q',f.q.trim());if(before)p.set('before',before);return p.toString();}
const time=(x:string)=>new Date(x).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
/** Who changed what and when, in words, by area. */
export function AuditLog(){const [f,setF]=useState({people:true,area:'',days:30,q:''});const [q,setQ]=useState('');
 const query=useInfiniteQuery({queryKey:['audit',f],initialPageParam:null as string|null,queryFn:({pageParam})=>api<Page>('/v2/settings/audit?'+params(f,pageParam)),getNextPageParam:last=>last.more?last.next:null});
 const header=<EntityHeader title="Журнал действий" description="Кто, что и когда менял в системе"/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const first=query.data.pages[0],items=query.data.pages.flatMap(p=>p.items);
 return <>{header}
  <form data-ui="filters" className={own.tools} onSubmit={e=>{e.preventDefault();setF({...f,q});}}>
   <Select label="Раздел" value={f.area} onChange={e=>setF({...f,area:e.target.value})}><option value="">Все разделы</option>{Object.entries(first.areas).map(([k,n])=><option key={k} value={k}>{n}</option>)}</Select>
   <Select label="Период" value={f.days} onChange={e=>setF({...f,days:Number(e.target.value)})}><option value={1}>Сегодня и вчера</option><option value={7}>7 дней</option><option value={30}>30 дней</option><option value={90}>90 дней</option><option value={365}>Год</option></Select>
   <SearchInput type="search" value={q} onValueChange={setQ} onClear={()=>setF({...f,q:''})} placeholder="Кто, что или номер" label="Поиск в журнале"/><Button type="submit" variant="secondary">Найти</Button>
   <label className={own.check}><input type="checkbox" checked={!f.people} onChange={e=>setF({...f,people:!e.target.checked})}/>Показывать автоматические действия</label></form>
  {items.length?<>{byDay(items).map(g=><section key={g.day} className={own.day}><h2>{g.day}</h2><ol>{g.items.map(i=><li key={i.id}>
   <time dateTime={i.at}>{time(i.at)}</time><div className={set.audit}><div><b>{i.who}</b> {i.text===i.action?<code>{i.action}</code>:i.text.charAt(0).toLowerCase()+i.text.slice(1)}{i.facts.length>0&&<span className={own.facts}> · {i.facts.join(' · ')}</span>}</div>
    <small><span>{i.area_name}</span>{!i.person&&<span>автоматически</span>}</small>{i.text!==i.action&&<code>{i.action}</code>}</div></li>)}</ol></section>)}
   {query.hasNextPage&&<Button variant="secondary" disabled={query.isFetchingNextPage} onClick={()=>void query.fetchNextPage()}>{query.isFetchingNextPage?'Загружаем…':'Показать ещё'}</Button>}</>
   :<EmptyState action={<Button variant="secondary" onClick={()=>{setQ('');setF({people:false,area:'',days:30,q:''});}}>Показать все действия</Button>} title="Ничего не нашли" description={f.people?'За этот период люди ничего не меняли в выбранном разделе. Можно показать автоматические действия или взять период больше.':'Попробуйте другой раздел или период.'}/>}
 </>;}
