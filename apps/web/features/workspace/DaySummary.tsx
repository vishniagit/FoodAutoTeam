'use client';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Sparkles} from 'lucide-react';
import {api} from '../../lib/api';
import {ErrorState} from '../../ui';
import {AiDraft} from '../../ui/AiDraft';
import styles from './MyDay.module.css';
type Status={provider_ready:boolean;configurable:boolean;tasks:{code:string;label:string;enabled:boolean;can_request:boolean}[]};
const code='day_summary';
/** Before the first run the day summary is one quiet line; the full AiDraft card appears once there is a job. Same query keys as AiDraft, so nothing is fetched twice. */
export function DaySummary({subjectId}:{subjectId:string}){
 const client=useQueryClient(),latestKey=['ai-job',code,subjectId];
 const status=useQuery({queryKey:['ai-status'],queryFn:()=>api<Status>('/v2/ai/status'),staleTime:60000});
 const task=status.data?.tasks.find(item=>item.code===code),ready=Boolean(task?.enabled&&task.can_request);
 const latest=useQuery({queryKey:latestKey,enabled:ready,queryFn:()=>api<{job:{status:string}|null}>(`/v2/ai/jobs/latest?task_code=${code}&subject_id=${encodeURIComponent(subjectId)}`)});
 const ask=useMutation({mutationFn:()=>api('/v2/ai/jobs','POST',{task_code:code,subject_id:subjectId,idempotency_key:'ai-'+crypto.randomUUID()}),onSuccess:job=>client.setQueryData(latestKey,{job})});
 if(!task||!task.can_request)return null;
 if(!ready||latest.data?.job||latest.error)return <div className={styles.summary}><AiDraft taskCode={code} subjectId={subjectId} title="Сводка дня от ИИ"/></div>;
 if(!latest.data)return null;
 return <section className={styles.aiLine} aria-labelledby="today-ai"><Sparkles size={16} aria-hidden="true"/><span className={styles.aiTitle} id="today-ai">Сводка дня от ИИ</span><button className="fat-link-button" onClick={()=>ask.mutate()} disabled={ask.isPending}>Собрать</button><span className={styles.aiHint}>Codex коротко перескажет вчерашние продажи и сигналы. Видите только вы.</span>{ask.error&&<ErrorState error={ask.error}/>}</section>;
}
