'use client';
import {useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {User} from '../lib/types';
import {AttachmentsWorkspace} from './AttachmentsWorkspace';
import {Select} from '../ui';
import {HelpHeading} from '../ui/ContextHelp';

type Task={id:string;title:string;source:string;version:number};
type TaskPage={items:Task[];next_cursor:string|null;has_more:boolean};
type Props={user:User;revision:number;onChange:()=>Promise<void>};
const path='/tasks-page?source=quality_claim&limit=25';
export function ClaimAttachmentsWorkspace(props:Props){
 const [session,setSession]=useState({user:props.user,revision:props.revision,key:0});
 const [restart,setRestart]=useState(0);
 if(session.user!==props.user||session.revision!==props.revision)setSession({user:props.user,revision:props.revision,key:session.key+1});
 return <ClaimAttachmentsSession key={session.key+':'+restart} {...props} restart={()=>setRestart(value=>value+1)}/>;
}
function ClaimAttachmentsSession({user,onChange,restart}:Props&{restart:()=>void}){
 const [page,setPage]=useState<TaskPage|null>(null),[selection,setSelection]=useState<{id:string;version:number}|null>(null),[error,setError]=useState(''),[loadingMore,setLoadingMore]=useState(false),[notice,setNotice]=useState('');
 const alive=useRef(false),pending=useRef(false);
 useEffect(()=>{let active=true;alive.current=true;api<TaskPage>(path).then(value=>{if(active)setPage(value);}).catch(error=>{if(active)setError(error instanceof Error?error.message:'Не удалось загрузить претензии');});return()=>{active=false;alive.current=false;};},[]);
 const claims=page?.items.filter(task=>task.source==='quality_claim')||[];
 const current=claims.find(row=>row.id===selection?.id);
 const stale=!!selection&&!!current&&current.version!==selection.version;
 const task=selection&&current?.version===selection.version?current:null;
 async function more(){
  if(!page?.next_cursor||pending.current)return;
  pending.current=true;setLoadingMore(true);setError('');
  try{const next=await api<TaskPage>(path+'&cursor='+encodeURIComponent(page.next_cursor));if(!alive.current)return;setPage(previous=>{
   if(!previous)return next;
   const rows=new Map(previous.items.map(row=>[row.id,row]));
   for(const row of next.items){const previous=rows.get(row.id);if(!previous||row.version>=previous.version)rows.set(row.id,row);}
   return {...next,items:[...rows.values()]};
  });}catch(error){if(alive.current)setError(error instanceof Error?error.message:'Не удалось загрузить следующую страницу');}
  finally{if(alive.current){pending.current=false;setLoadingMore(false);}}
 }
 async function uploaded(version:number){if(!alive.current)return;setSelection(null);setNotice('Вложение сохранено. Актуальная версия претензии: '+version+'. Выберите претензию снова после обновления списка.');await onChange();}
 return <section className="panel evidence-panel" data-help-anchor><HelpHeading as="h2" help={{id:'claim-attachments-workspace.9416a30e'}}>Материалы претензий по качеству</HelpHeading><p>Фото и документы привязываются к доступной вам задаче претензии и её версии. После обновления выберите актуальную версию из загруженного списка.</p>
 {error&&<p className="error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
 {!page&&!error&&<p role="status">Загрузка претензий…</p>}
 {page&&<><p className="panel-note">Загружено претензий: {claims.length}{page.has_more?' · есть следующая страница':''}.</p><Select label="Претензия" value={stale?'':selection?.id||''} onChange={event=>{const row=claims.find(row=>row.id===event.target.value);setSelection(row?{id:row.id,version:row.version}:null);setNotice('');}}><option value="">Выберите претензию</option>{claims.map(row=><option key={row.id} value={row.id}>{row.title} · v{row.version}</option>)}</Select>
 {stale&&<p role="status">Версия претензии изменилась: актуальная v{current?.version}. Выберите её снова.</p>}
 {task&&<AttachmentsWorkspace user={user} objectType="quality_claim" objectId={task.id} objectVersion={task.version} onChange={uploaded}/>}
 {!claims.length&&<p className="empty">На загруженной странице доступных претензий нет.</p>}
 {page.has_more&&page.next_cursor&&<button className="fat-button fat-button-secondary secondary" disabled={loadingMore} onClick={more}>{loadingMore?'Загрузка следующей страницы…':'Загрузить ещё претензии'}</button>}</>}
 <button className="fat-button fat-button-secondary secondary" onClick={restart}>Обновить список претензий</button></section>;
}
