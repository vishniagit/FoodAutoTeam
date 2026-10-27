'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Copy,Sparkles,ThumbsDown,ThumbsUp} from 'lucide-react';
import {api} from '../lib/api';
import {Badge,Button,ErrorState} from './index';
import styles from './AiDraft.module.css';

type Status={provider_ready:boolean;configurable:boolean;tasks:{code:string;label:string;enabled:boolean;can_request:boolean}[]};
type Job={id:string;status:'queued'|'running'|'done'|'failed';result:Record<string,unknown>|null;error:string|null;decision:'accepted'|'rejected'|null;finished_at:string|null};
type ContentDraft={title:string;description:string;highlights:string[];missing:string[]};

const key=()=>'ai-'+crypto.randomUUID();

/** A queued model draft for one subject: ask, wait, read, then accept or reject. Nothing is saved
 * into the record by this panel; the person copies what fits into the usual editor. */
export function AiDraft({taskCode,subjectId,title='Черновик с ИИ'}:{taskCode:string;subjectId:string;title?:string}){
 const client=useQueryClient();
 const status=useQuery({queryKey:['ai-status'],queryFn:()=>api<Status>('/v2/ai/status'),staleTime:60000});
 const task=status.data?.tasks.find(item=>item.code===taskCode);
 const latestKey=['ai-job',taskCode,subjectId];
 const latest=useQuery({queryKey:latestKey,enabled:Boolean(task?.enabled&&task.can_request),
  queryFn:()=>api<{job:Job|null}>(`/v2/ai/jobs/latest?task_code=${encodeURIComponent(taskCode)}&subject_id=${encodeURIComponent(subjectId)}`),
  refetchInterval:query=>{const job=query.state.data?.job;return job&&(job.status==='queued'||job.status==='running')?3000:false;}});
 const ask=useMutation({mutationFn:()=>api<Job>('/v2/ai/jobs','POST',{task_code:taskCode,subject_id:subjectId,idempotency_key:key()}),
  onSuccess:job=>client.setQueryData(latestKey,{job})});
 const decide=useMutation({mutationFn:({id,decision,rating}:{id:string;decision:'accepted'|'rejected';rating:number})=>api(`/v2/ai/jobs/${id}/decision`,'POST',{decision,rating}),
  onSuccess:()=>void client.invalidateQueries({queryKey:latestKey})});
 const [copied,setCopied]=useState(false);
 if(!task||!task.can_request)return null;
 if(!task.enabled)return status.data?.configurable?<p className={styles.hint}><Sparkles size={15} aria-hidden="true"/>«{task.label}» можно включить в настройках ИИ.</p>:null;
 const job=latest.data?.job??null,busy=job?.status==='queued'||job?.status==='running';
 const draft=job?.status==='done'?job.result as ContentDraft:null;
 const text=draft?[draft.title,'',draft.description,'',...draft.highlights.map(item=>'• '+item)].join('\n'):'';
 return <section className={'fat-panel '+styles.panel} aria-labelledby={'ai-'+taskCode} aria-busy={busy}>
  <header className={styles.head}><h2 id={'ai-'+taskCode}><Sparkles size={18} aria-hidden="true"/>{title}</h2>
   <Button variant={job?'secondary':'primary'} onClick={()=>ask.mutate()} disabled={busy||ask.isPending}>{job?'Ещё вариант':'Подготовить черновик'}</Button></header>
  {ask.error&&<ErrorState error={ask.error}/>}
  {!job&&<p className={styles.hint}>Codex напишет черновик по данным товара. Ничего не сохранится без вас.</p>}
  {busy&&<p className={styles.wait} role="status"><span className={styles.dot} aria-hidden="true"/>{job.status==='queued'?'В очереди…':'Codex пишет черновик. Обычно 20–60 секунд.'}</p>}
  {job?.status==='failed'&&<p className="fat-negative" role="alert">{job.error}</p>}
  {draft&&job&&<div className={styles.result}>
   <h3>{draft.title}</h3>
   {draft.description.split(/\n+/).map((part,index)=><p key={index}>{part}</p>)}
   <ul>{draft.highlights.map(item=><li key={item}>{item}</li>)}</ul>
   {draft.missing.length>0&&<p className={styles.missing}><Badge tone="warning">Не хватает данных</Badge> {draft.missing.join(', ')}</p>}
   <footer className={styles.actions}>
    <Button variant="secondary" onClick={()=>void navigator.clipboard?.writeText(text).then(()=>setCopied(true))}><Copy size={15} aria-hidden="true"/>{copied?'Скопировано':'Скопировать'}</Button>
    {job.decision?<span className="fat-muted">{job.decision==='accepted'?'Отмечено: подходит':'Отмечено: не подходит'}</span>:<>
     <Button variant="secondary" disabled={decide.isPending} onClick={()=>decide.mutate({id:job.id,decision:'accepted',rating:1})}><ThumbsUp size={15} aria-hidden="true"/>Подходит</Button>
     <Button variant="secondary" disabled={decide.isPending} onClick={()=>decide.mutate({id:job.id,decision:'rejected',rating:-1})}><ThumbsDown size={15} aria-hidden="true"/>Не подходит</Button></>}
   </footer>
   <small className="fat-muted">Черновик модели: проверьте факты перед публикацией. Числа и обещания, которых нет в данных товара, отсекаются автоматически.</small>
  </div>}
 </section>;
}
