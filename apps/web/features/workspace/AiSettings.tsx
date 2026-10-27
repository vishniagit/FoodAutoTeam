'use client';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Sparkles} from 'lucide-react';
import {api} from '../../lib/api';
import {Badge,ErrorState} from '../../ui';
import styles from './AiSettings.module.css';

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
 </section>;
}
