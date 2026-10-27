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
type DaySummary={headline:string;points:string[];first_step:string};
type View={heading:string;body:string[];list:string[];missing?:string[];next?:string};
/** Each task's output shown the same way: a heading, paragraphs, a list and an optional next step. */
const VIEWS:Record<string,(result:Record<string,unknown>)=>View>={
 content_draft:result=>{const d=result as ContentDraft;return {heading:d.title,body:d.description.split(/\n+/),list:d.highlights,missing:d.missing};},
 day_summary:result=>{const d=result as DaySummary;return {heading:d.headline,body:[],list:d.points,next:d.first_step};},
};
const INTRO:Record<string,string>={content_draft:'Codex напишет черновик по данным товара. Ничего не сохранится без вас.',
 day_summary:'Codex коротко перескажет вчерашние продажи и сигналы по вашим правам. Сводку видите только вы.'};
const ASK:Record<string,[string,string]>={content_draft:['Подготовить черновик','Ещё вариант'],day_summary:['Собрать сводку','Обновить сводку']};

const key=()=>'ai-'+crypto.randomUUID();

/** A queued model draft for one subject: ask, wait, read, then accept or reject. Nothing is saved
 * into the record by this panel; the person copies what fits into the usual editor. */
export function AiDraft({taskCode,subjectId,title='Черновик с ИИ'}:{taskCode:string;subjectId:string;title?:string}){
 const [askFirst,askAgain]=ASK[taskCode]??['Подготовить черновик','Ещё вариант'];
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
 const draft=job?.status==='done'&&job.result?(VIEWS[taskCode]??VIEWS.content_draft)(job.result):null;
 const text=draft?[draft.heading,'',...draft.body,'',...draft.list.map(item=>'• '+item),...(draft.next?['','Первый шаг: '+draft.next]:[])].join('\n'):'';
 return <section className={'fat-panel '+styles.panel} aria-labelledby={'ai-'+taskCode} aria-busy={busy}>
  <header className={styles.head}><h2 id={'ai-'+taskCode}><Sparkles size={18} aria-hidden="true"/>{title}</h2>
   <Button variant={job?'secondary':'primary'} onClick={()=>ask.mutate()} disabled={busy||ask.isPending}>{job?askAgain:askFirst}</Button></header>
  {ask.error&&<ErrorState error={ask.error}/>}
  {!job&&<p className={styles.hint}>{INTRO[taskCode]??INTRO.content_draft}</p>}
  {busy&&<p className={styles.wait} role="status"><span className={styles.dot} aria-hidden="true"/>{job.status==='queued'?'В очереди…':'Codex готовит ответ. Обычно 20–60 секунд.'}</p>}
  {job?.status==='failed'&&<p className="fat-negative" role="alert">{job.error}</p>}
  {draft&&job&&<div className={styles.result}>
   <h3>{draft.heading}</h3>
   {draft.body.map((part,index)=><p key={index}>{part}</p>)}
   <ul>{draft.list.map(item=><li key={item}>{item}</li>)}</ul>
   {draft.next&&<p className={styles.next}><Badge tone="info">Первый шаг</Badge> {draft.next}</p>}
   {draft.missing&&draft.missing.length>0&&<p className={styles.missing}><Badge tone="warning">Не хватает данных</Badge> {draft.missing.join(', ')}</p>}
   <footer className={styles.actions}>
    <Button variant="secondary" onClick={()=>void navigator.clipboard?.writeText(text).then(()=>setCopied(true))}><Copy size={15} aria-hidden="true"/>{copied?'Скопировано':'Скопировать'}</Button>
    {job.decision?<span className="fat-muted">{job.decision==='accepted'?'Отмечено: подходит':'Отмечено: не подходит'}</span>:<>
     <Button variant="secondary" disabled={decide.isPending} onClick={()=>decide.mutate({id:job.id,decision:'accepted',rating:1})}><ThumbsUp size={15} aria-hidden="true"/>Подходит</Button>
     <Button variant="secondary" disabled={decide.isPending} onClick={()=>decide.mutate({id:job.id,decision:'rejected',rating:-1})}><ThumbsDown size={15} aria-hidden="true"/>Не подходит</Button></>}
   </footer>
   <small className="fat-muted">{taskCode==='day_summary'?'Пересказ модели: цифры взяты из отчётов, подробности — по ссылкам в блоках ниже.':'Черновик модели: проверьте факты перед публикацией. Числа и обещания, которых нет в данных товара, отсекаются автоматически.'}</small>
  </div>}
 </section>;
}
