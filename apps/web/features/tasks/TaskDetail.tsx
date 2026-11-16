'use client';
import {taskDeadline,undatedLast} from '../../lib/taskDeadline';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {timestamp} from '../../lib/format';
import {Badge,Button,ErrorState,Skeleton,Select} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {DiscussionThread} from '../../components/DiscussionThread';
import {useSession} from '../workspace/AppShell';
import {TaskEdit} from './TaskEdit';
import {TaskChecklist} from './TaskChecklist';
import {TaskTime} from './TaskTime';
import {SignalGroup} from './SignalGroup';
import {type Detail,type Context,STATUS,ACTION,tone,due,taskSourceName,taskTitle} from './taskModel';
import {useChange} from './useTaskChange';
import styles from './Tasks.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
export function TaskDetail({id}:{id:string}){const user=useSession();
 const query=useQuery({queryKey:['task',id],queryFn:()=>api<Detail>('/v2/tasks/'+id)});
 const change=useChange();
 if(query.isPending)return <Skeleton/>;
 if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const task=query.data;
 const transitions:Record<string,string[]>={open:['in_progress','cancelled'],in_progress:['waiting','done','cancelled'],waiting:['in_progress',...(user.permissions.includes('tasks.approve')?['done']:[]),'cancelled']};
 return <>
 {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
 <section className="fat-panel"><h2>{task.priority==='high'&&!task.automatic&&<span className={styles.high} title="Высокий приоритет" aria-label="Высокий приоритет">!</span>}{taskTitle(task.title)}</h2>
  <p><Badge tone={tone(task)}>{task.status_name}</Badge>{task.bucket==='overdue'&&<> <Badge tone="error">{due(task)}</Badge></>}</p>
  <dl className="fat-detail">
   <div><dt>Роль<ContextHelp help={{id:'tasks-task-detail.ab51a3ac'}}/></dt><dd>{task.role_name}{task.assignee_name?' · '+task.assignee_name:''}</dd></div>
   <div><dt>Срок<ContextHelp help={{id:'tasks-task-detail.71e1ea68'}}/></dt><dd>{taskDeadline(task.due_at)}</dd></div>
   <div><dt>Откуда<ContextHelp help={{id:'tasks-task-detail.b17b142c'}}/></dt><dd>{taskSourceName(task.source_name)}</dd></div>
   <div><dt>Создана<ContextHelp help={{id:'tasks-task-detail.2ca3cb47'}}/></dt><dd>{timestamp(task.created_at)}</dd></div>
   {task.product&&<div><dt>Товар<ContextHelp help={{id:'tasks-task-detail.638867d5'}}/></dt><dd><Link className="fat-link" href={'/products/'+task.product.id}>{task.product.name}</Link></dd></div>}
   <div><dt>Приоритет<ContextHelp help={{id:'tasks-task-detail.b5b6ddbf'}}/></dt><dd>{task.priority==='high'?'Высокий':'Обычный'}</dd></div>
  </dl>
  <TaskFields task={task} writable={!task.automatic&&task.can_update&&user.permissions.includes('tasks.write')&&!['done','cancelled'].includes(task.status)}/>
  <TaskEdit key={task.id} task={task} writable={user.permissions.includes('tasks.write')} manager={user.permissions.includes('team.write')} roleName={task.role_name}/>
  {(!task.can_update||!user.permissions.includes('tasks.write'))&&<p className="fat-muted">{task.can_update?'У вас доступ только к просмотру.':'Изменять задачу может её исполнитель или руководитель.'}</p>}
  <TaskChecklist task={task} writable={user.permissions.includes('tasks.write')}/>
  {task.grouped_into&&<p>Работа перенесена в <Link className="fat-link" href={'/tasks/'+task.grouped_into}>сводную задачу</Link>. История этой задачи сохранена.</p>}
  {task.signal_group&&<SignalGroup key={task.id} group={task.signal_group}/>}
  {task.context&&<TaskContext context={task.context}/>}
  {task.chat_origin&&<ChatTaskOrigin origin={task.chat_origin}/>}
  {task.related.length>0&&task.product&&<div className={styles.related}><HelpHeading as="h3" help={{id:'tasks-task-detail.1206b02c'}}>Ещё по товару «{task.product.name}»</HelpHeading><ul>{[...task.related].sort(undatedLast).map(r=><li key={r.id}><Link className="fat-link" href={'/tasks/'+r.id}>{taskTitle(r.title)}</Link><small>{taskSourceName(r.source_name)} · {r.role_name} · {r.due_at!==null&&r.bucket==='overdue'?<span className="fat-negative">{r.overdue_days?`просрочена на ${r.overdue_days} дн.`:'просрочена сегодня'}</span>:r.due_at===null?'Без срока':'срок '+taskDeadline(r.due_at)}</small></li>)}</ul></div>}
  {change.error&&<ErrorState error={change.error}/>}
  <div className={'fat-row '+styles.detailActions}>{task.href&&<Link className="fat-button fat-button-primary" href={task.href}>Открыть: {task.link_label}</Link>}
   {task.can_update&&user.permissions.includes('tasks.write')&&(transitions[task.status]??[]).map(status=><Button key={status} variant="secondary" disabled={change.isPending} onClick={()=>change.mutate({task,status})}>{ACTION[status]}</Button>)}</div>
  {task.automatic&&(task.status==='open'||task.status==='in_progress')&&<p className="fat-muted">Задачу создало правило. Она закроется сама, когда причины не станет, — закрывать вручную не обязательно.</p>}
 </section>
 {task.history.length>0&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'tasks-task-detail.d5fec747'}}>История</HelpHeading><ul className="fat-list">{task.history.map((h,i)=><li key={i}>{h.from?`${STATUS[h.from]??h.from} → ${STATUS[h.to]??h.to}`:STATUS[h.to]??h.to}<small className={styles.meta}><span>{timestamp(h.at)}</span><span>{h.how}</span></small></li>)}</ul></section>}
 <TaskTime id={task.id}/>
 <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'tasks-task-detail.8fdd5693'}}>Обсуждение</HelpHeading><DiscussionThread kind="task" identity={task.id} user={user}/></section>
 </>;}

function TaskContext({context}:{context:Context}){return <div className={styles.context}><HelpHeading as="h3" help={{id:'tasks-task-detail.2edd9235'}}>Почему эта задача</HelpHeading>
 {context.facts.length>0&&<dl className="fat-detail">{context.facts.map(f=><div key={f.label}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>}
 {context.quote&&<blockquote className="fat-quote">{context.quote}</blockquote>}
 {context.lines.length>0&&<>{context.title&&<strong>{context.title}</strong>}<ul>{context.lines.map(l=><li key={l}>{l}</li>)}</ul></>}
 </div>;}
function ChatTaskOrigin({origin}:{origin:NonNullable<Detail['chat_origin']>}){return <section className={styles.context}><h3>Основание из чата «{origin.chat_title}»</h3><p>{origin.author} · {timestamp(origin.sent_at)} · версия сообщения {origin.message_version}</p><blockquote className="fat-quote">{origin.message_text||'Сообщение с файлом'}</blockquote>{origin.files.length>0&&<ul>{origin.files.map(f=><li key={f.id}><a href={f.href} download={f.file_name}>{f.file_name}</a></li>)}</ul>}{origin.href?<Link className="fat-link" href={origin.href}>Открыть сообщение в чате</Link>:<p className="fat-muted">Исходная переписка недоступна по вашим правам. Сохранённое основание задачи доступно.</p>}</section>}
export function TaskPreview({id}:{id:string}){
 const query=useQuery({queryKey:['task',id],queryFn:()=>api<Detail>('/v2/tasks/'+id)});
 if(query.isPending)return <Skeleton/>;
 if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const task=query.data;
 return <>{task.context?<TaskContext context={task.context}/>:<p className="fat-muted">{task.automatic?'Задача создана автоматически. Подробности и обсуждение доступны в её карточке.':'Задача поставлена вручную. Уточнения можно оставить в обсуждении.'}</p>}<Link href={'/tasks/'+id} className="fat-button fat-button-secondary fat-more-link">Открыть задачу и обсуждение →</Link></>;
}

function TaskFields({task,writable}:{task:Detail;writable:boolean}){const [snapshot,setSnapshot]=useState<Detail|null>(null);
 return <>{writable&&<Button variant="secondary" onClick={()=>setSnapshot(task)}>Изменить название и приоритет</Button>}<GuardedDialog open={!!snapshot} onOpenChange={open=>{if(!open)setSnapshot(null)}} title="Изменить задачу">{snapshot&&<TaskFieldsEditor task={snapshot} available={writable} done={()=>setSnapshot(null)}/>}</GuardedDialog></>;
}
function TaskFieldsEditor({task,available,done}:{task:Detail;available:boolean;done:()=>void}){const client=useQueryClient();const [title,setTitle]=useState(task.title),[priority,setPriority]=useState(task.priority);
 const mutation=useMutation({mutationFn:()=>api('/v2/tasks/'+task.id+'/details','PUT',{version:task.version,title:title.trim(),priority}),onSuccess:()=>{done();for(const key of ['task','tasks-v2','day'])void client.invalidateQueries({queryKey:[key]})}});
 return <GuardedForm draft={{title,priority}} busy={mutation.isPending} error={mutation.error} reviewHref={'/tasks/'+task.id} className={styles.edit} onSubmit={e=>{e.preventDefault();if(available&&title.trim().length>=3)return mutation.mutateAsync()}}><fieldset disabled={!available} style={{border:0,padding:0,minWidth:0}}><label>Название задачи<input value={title} onChange={e=>setTitle(e.target.value)} minLength={3} maxLength={200} required/></label><Select label="Приоритет" value={priority} onChange={e=>setPriority(e.target.value)}><option value="normal">Обычный</option><option value="high">Высокий</option></Select></fieldset>{!available&&<p role="status">Задача закрыта или доступ к изменению изменился. Правки сохранены в этом окне.</p>}{mutation.error&&<ErrorState error={mutation.error}/>}<Button variant="secondary" disabled={!available||mutation.isPending||title.trim().length<3||(title===task.title&&priority===task.priority)} type="submit">Сохранить задачу</Button></GuardedForm>;
}
