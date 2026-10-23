'use client';
import {AdaptiveTable} from './AdaptiveTable';
import {useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {roleNames,type User} from '../lib/types';
import {ContextHelp} from '../ui/ContextHelp';

type Row={node_id:string;name:string;kind:string;lanes:{id:string;name:string}[];raci:{R:string[];A:string[];C:string[];I:string[]};task_type_code:string|null;prompt_family_id:string|null;prompt_family_version:number|null;immutable_prompt_version_id:null};
type Document={map_id:string;version_id:string;number:number;source_sha256:string;document_hash:string;created_at:string;status:string;executable:boolean;company_accepted:boolean;traceability:Row[];issues:{code:string;id?:string|null;kind?:string|null}[];flows:{id:string;source:string;target:string;name:string}[]};
const PAGE_SIZE=25;

export function ProcessDocumentationPreview({user,identity,number}:{user:User;identity:string;number:number}){
 const [session,setSession]=useState({user,key:0});
 if(session.user!==user)setSession({user,key:session.key+1});
 const scope=JSON.stringify([user.roles,user.permissions]);
 return <PreviewSession key={`${session.key}:${scope}:${identity}:${number}`} user={user} identity={identity} number={number}/>;
}

function PreviewSession({user,identity,number}:{user:User;identity:string;number:number}){
 const [document,setDocument]=useState<Document|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[page,setPage]=useState(0);
 const alive=useRef(false),sequence=useRef(0);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const allowed=user.permissions.includes('tasks.read');
 const endpoint=`/process-documentation/${encodeURIComponent(identity)}/versions/${number}`;
 async function open(){
  if(!allowed||busy)return;const request=++sequence.current;setBusy(true);setError('');
  try{const result=await api<Document>(endpoint);if(alive.current&&request===sequence.current){
   if(result.map_id!==identity||result.number!==number)throw new Error('Получена другая версия процесса. Повторите просмотр.');
   setDocument(result);setPage(0);
  }}catch(e){if(alive.current&&request===sequence.current)setError(e instanceof Error?e.message:'Не удалось загрузить описание');}
  finally{if(alive.current&&request===sequence.current)setBusy(false);}
 }
 if(!allowed)return <section className="panel"><p>Нет доступа к описанию процесса.</p></section>;
 const rows=document?.traceability.slice(page*PAGE_SIZE,(page+1)*PAGE_SIZE)||[];
 return <section aria-label="Описание и RACI процесса" className="panel">
  <h4>Черновик описания и RACI</h4><p className="panel-note">Снимок выбранной версии {number}. Не принят компанией и не запускает процесс. R — только явная роль дорожки; A/C/I не назначены.</p>
  <button className="fat-button fat-button-secondary secondary" type="button" disabled={busy} onClick={open}>{busy?'Загрузка описания…':document?'Обновить описание версии':'Показать описание версии'}</button>
  {error&&<p className="error" role="alert">{error}</p>}
  {document&&<>
   <p>Версия источника: {document.number} · создана {document.created_at} · статус: черновик.</p>
   <details><summary>Версия и контрольные суммы источника</summary><p>ID версии: {document.version_id}</p><p>SHA-256 XML: {document.source_sha256}</p><p>SHA-256 описания: {document.document_hash}</p></details>
   <p><a className="fat-button fat-button-secondary secondary" href={`/api${endpoint}/markdown`} download="process-draft.md">Скачать черновик Markdown</a></p>
   <p className="panel-note">Семейство промпта и его сохранённая версия не являются ID неизменяемой версии промпта. Условия шлюзов и эскалации не интерпретируются.</p>
   <div className="table-scroll"><AdaptiveTable mobileLayout="table"><caption>Связи шагов и черновик RACI</caption><thead><tr><th>Шаг<ContextHelp help={{id:'process-documentation-preview.ee899dd5'}}/></th><th>Тип<ContextHelp help={{id:'process-documentation-preview.d25691ca'}}/></th><th>Дорожка<ContextHelp help={{id:'process-documentation-preview.59fc0d5e'}}/></th><th>R</th><th>A / C / I<ContextHelp help={{id:'process-documentation-preview.f57f4091'}}/></th><th>Тип задачи<ContextHelp help={{id:'process-documentation-preview.f02382e8'}}/></th><th>Семейство промпта<ContextHelp help={{id:'process-documentation-preview.e030e4c8'}}/></th></tr></thead><tbody>{rows.map(row=><tr key={row.node_id}>
    <td>{row.name||row.node_id}<details><summary>ID шага</summary>{row.node_id}</details></td><td>{row.kind}</td><td>{row.lanes.map(lane=>lane.name||lane.id).join('; ')||'Нет дорожки'}</td>
    <td>{row.raci.R.map(role=>roleNames[role]||role).join(', ')||'Не назначен'}</td><td>Не назначены</td><td>{row.task_type_code||'Нет связи'}</td>
    <td>{row.prompt_family_id?`${row.prompt_family_id} · версия семейства ${row.prompt_family_version}`:'Нет связи'}</td>
   </tr>)}</tbody></AdaptiveTable></div>
   {document.traceability.length===0&&<p>В сохранённой версии нет шагов.</p>}
   <div className="toolbar"><button className="fat-button fat-button-secondary secondary" type="button" disabled={page===0} onClick={()=>setPage(value=>value-1)}>Предыдущие шаги</button><span>Шаги {document.traceability.length?`${page*PAGE_SIZE+1}–${Math.min((page+1)*PAGE_SIZE,document.traceability.length)}`:'0'} из {document.traceability.length}</span><button className="fat-button fat-button-secondary secondary" type="button" disabled={(page+1)*PAGE_SIZE>=document.traceability.length} onClick={()=>setPage(value=>value+1)}>Следующие шаги</button></div>
   <details><summary>Замечания сохранённого снимка ({document.issues.length})</summary>{document.issues.length?<ul>{document.issues.slice(0,25).map((issue,index)=><li key={index}>{issue.code}: {issue.id||issue.kind||'без ID'}</li>)}</ul>:<p>Замечания parser отсутствуют; это не подтверждает полноту процесса.</p>}{document.issues.length>25&&<p>Первые 25 замечаний; полный список в Markdown.</p>}</details>
   <details><summary>Сохранённые потоки ({document.flows.length})</summary><ul>{document.flows.slice(0,25).map(flow=><li key={flow.id}>{flow.name||flow.id}: {flow.source} → {flow.target}</li>)}</ul>{document.flows.length>25&&<p>Первые 25 потоков; полный список в Markdown.</p>}</details>
  </>}
 </section>;
}
