'use client';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Sparkles} from 'lucide-react';
import {api} from '../../lib/api';
import {Badge,ErrorState} from '../../ui';
import {number,timestamp} from '../../lib/format';
import styles from './AiSettings.module.css';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';

type Journal={days:number;tasks:{code:string;label:string;total:number;done:number;failed:number;accepted:number;rejected:number;median_seconds:number|null}[];recent:{id:string;label:string;status:string;created_at:string;decision:string|null;error:string|null}[]};
const STATUS:Record<string,string>={queued:'В очереди',running:'Готовится',done:'Готово',failed:'Ошибка'};
const DECISION:Record<string,string>={accepted:'подходит',rejected:'не подходит'};
const wait=(seconds:number|null)=>seconds==null?'—':seconds<90?number(seconds)+' с':number(Math.round(seconds/60))+' мин';
/** Journal rows in the order of the switches above. */
const journalColumns:ColumnDef<Journal['tasks'][number]>[]=[
 {id:'label',header:'Функция',accessorKey:'label'},
 {id:'total',header:'Запусков',cell:({row:{original:t}})=>number(t.total)},
 {id:'failed',header:'Ошибок',cell:({row:{original:t}})=>number(t.failed)},
 {id:'accepted',header:'Подходит',cell:({row:{original:t}})=>number(t.accepted)},
 {id:'rejected',header:'Не подходит',cell:({row:{original:t}})=>number(t.rejected)},
 {id:'wait',header:'Обычно готово за',cell:({row:{original:t}})=>wait(t.median_seconds)},
];
type Status={provider_ready:boolean;configurable:boolean;daily_limit:number;used_today:number;tasks:{code:string;label:string;enabled:boolean;version:number}[]};

/** Admin switches for the queued AI drafts (Codex on the server, ChatGPT subscription). */
export function AiSettings(){
 const client=useQueryClient();
 const query=useQuery({queryKey:['ai-status'],queryFn:()=>api<Status>('/v2/ai/status')});
 const save=useMutation({mutationFn:({code,enabled,version}:{code:string;enabled:boolean;version:number})=>api('/v2/ai/tasks/'+code,'PUT',{enabled,version}),
  onSettled:()=>void client.invalidateQueries({queryKey:['ai-status']})});
 const d=query.data;
 if(!d?.configurable)return null;
 return <section className="fat-panel fat-stack-card" aria-labelledby="ai-settings-title">
  <h2 id="ai-settings-title" className={styles.title}><Sparkles size={18} aria-hidden="true"/> ИИ-функции</h2>
  <p className="fat-muted">Черновики готовит Codex на сервере по подписке ChatGPT: оплата за запрос не списывается, данные уходят в OpenAI. Персональные данные покупателей не отправляются. Сегодня запросов: {d.used_today} из {d.daily_limit}.</p>
  {!d.provider_ready&&<Badge tone="warning">Codex не найден на сервере</Badge>}
  {save.error&&<ErrorState error={save.error}/>}
  <ul className={styles.list}>{d.tasks.map(task=><li key={task.code}><label className="fat-check"><input type="checkbox" checked={task.enabled} disabled={save.isPending||!d.provider_ready&&!task.enabled}
   onChange={event=>save.mutate({code:task.code,enabled:event.target.checked,version:task.version})}/>{task.label}</label></li>)}</ul>
  <AiJournal/>
 </section>;
}

/** What the drafts did over the last weeks: runs, failures and people's verdicts. */
function AiJournal(){
 const query=useQuery({queryKey:['ai-journal'],queryFn:()=>api<Journal>('/v2/ai/journal')});
 const d=query.data;
 if(query.error)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 if(!d||!d.tasks.some(task=>task.total))return null;
 return <details className={styles.journal}><summary>Журнал за {d.days} дней</summary>
  <DataTable data={d.tasks} columns={journalColumns} label="Журнал ИИ-функций" stickyHeader={false} sortable={false} rowId={t=>t.code}/>
  <h3>Последние запуски</h3>
  <ul className={styles.recent}>{d.recent.map(job=><li key={job.id}><span>{job.label}</span><span>{timestamp(job.created_at)}</span><span data-status={job.status}>{STATUS[job.status]??job.status}{job.decision&&' · '+DECISION[job.decision]}</span>{job.error&&<small>{job.error}</small>}</li>)}</ul>
 </details>;
}
