'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {useForm} from 'react-hook-form';
import {z} from 'zod';
import {zodResolver} from '@hookform/resolvers/zod';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {timestamp} from '../../lib/format';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {DiscussionThread} from '../../components/DiscussionThread';
import {useSession} from '../workspace/AppShell';
import {TaskEdit,type Editable} from './TaskEdit';
import {TaskChecklist,type Checkable} from './TaskChecklist';
import {TaskTime} from './TaskTime';
import styles from './Tasks.module.css';
type Bucket='overdue'|'today'|'week'|'later';
type Item={id:string;title:string;status:string;status_name:string;priority:string;role:string;role_name:string;source:string;source_name:string;automatic:boolean;
 due_at:string;created_at:string;bucket:Bucket|null;overdue_days:number;product:{id:string;name:string;code:string}|null;href:string|null;link_label:string|null;
 assignee_name:string|null;version:number;can_update:boolean;next:string|null;closed_at?:string;closed_how?:string|null};
type Count={key:string;name:string;count:number};
type Queue={items:Item[];closed:boolean;more:boolean;closed_days:number;buckets:Record<Bucket,number>;roles:Count[];sources:Count[]};
type Context={facts:{label:string;value:string}[];quote:string|null;title:string|null;lines:string[]};
type Related={id:string;title:string;source_name:string;role_name:string;bucket:Bucket|null;overdue_days:number;due_at:string;status_name:string};
type Detail=Item&Editable&Checkable&{related:Related[];object_ref:string|null;history:{at:string;from:string|null;to:string;how:string}[];context:Context|null};
const VIEWS:{key:string;label:string}[]=[{key:'overdue',label:'Просрочено'},{key:'today',label:'Сегодня'},{key:'week',label:'На неделе'},{key:'later',label:'Позже'},{key:'open',label:'Все открытые'},{key:'closed',label:'Завершённые'}];
const PAGE=50;
const ACTION:Record<string,string>={in_progress:'Взять в работу',waiting:'На согласование',done:'Завершить',cancelled:'Отменить'};
const tone=(t:Item)=>t.status==='done'?'success':t.status==='cancelled'?'neutral':t.status==='waiting'?'warning':t.bucket==='overdue'?'error':'neutral';
function due(t:Item){if(t.bucket==='overdue')return t.overdue_days?`просрочена на ${t.overdue_days} дн.`:'просрочена сегодня';if(t.closed_at)return (t.status==='done'?'закрыта ':'отменена ')+timestamp(t.closed_at)+(t.closed_how?' · '+t.closed_how:'');return 'срок '+timestamp(t.due_at);}
const schema=z.object({title:z.string().trim().min(3,'Введите не менее 3 символов').max(200),role:z.string(),priority:z.enum(['normal','high']),due_days:z.number().min(1).max(365)});
function useChange(onDone?:()=>void){const client=useQueryClient();return useMutation({mutationFn:({task,status}:{task:{id:string;version:number};status:string})=>api('/tasks/'+task.id,'PATCH',{version:task.version,status}),
 onSettled:()=>{void client.invalidateQueries({queryKey:['tasks-v2']});void client.invalidateQueries({queryKey:['task']});void client.invalidateQueries({queryKey:['day']});onDone?.();}});}
export function Tasks({id}:{id?:string}){const user=useSession(),client=useQueryClient(),router=useRouter(),params=useSearchParams();
 const create=params.get('create')==='1';
 const dialog=<Dialog open={create} onOpenChange={open=>{if(!open)router.push('/tasks');}} title="Новая задача"><CreateTask onCreated={()=>{void client.invalidateQueries({queryKey:['tasks-v2']});void client.invalidateQueries({queryKey:['day']});router.push('/tasks?view=open');}}/></Dialog>;
 const exported=new URLSearchParams([...params.entries()].filter(([key])=>['role','source','status','q'].includes(key)));const view=params.get('view')??'';if(view==='closed')exported.set('closed','true');else if(view)exported.set('view',view);
 const action=<div className="fat-row"><Link className="fat-button fat-button-secondary" href="/tasks/recurring">Повторяющиеся</Link><Link className="fat-button fat-button-secondary" href="/tasks/templates">Типовые задачи</Link>{!id&&<a className="fat-button fat-button-secondary" download href={'/api/v2/tasks/export'+(exported.size?'?'+exported:'')}>Выгрузить в CSV</a>}{user.permissions.includes('tasks.write')&&<Button onClick={()=>router.push('/tasks?create=1')}>Создать задачу</Button>}</div>;
 if(id)return <><EntityHeader title="Задача" action={action}/><Link href="/tasks">← Все задачи</Link><TaskDetail id={id}/>{dialog}</>;
 return <><EntityHeader title={user.roles.some(r=>r==='head'||r==='admin')?'Задачи команды':'Мои задачи'} description="Что сделать и к какому сроку: задачи от правил и поставленные вручную" action={action}/><Queue/>{dialog}</>;}
function Queue(){const user=useSession(),router=useRouter(),params=useSearchParams();
 const role=params.get('role')??'',source=params.get('source')??'',q=params.get('q')??'',fallback=params.get('view');
 const closed=fallback==='closed';
 const query=useQuery({queryKey:['tasks-v2',closed],queryFn:()=>api<Queue>('/v2/tasks'+(closed?'?closed=true':''))});
 const [selected,setSelected]=useState<string[]>([]);const [result,setResult]=useState('');const [limit,setLimit]=useState(PAGE);
 const set=(key:string,value:string)=>{const next=new URLSearchParams(params.toString());if(value)next.set(key,value);else next.delete(key);setSelected([]);setResult('');setLimit(PAGE);router.push('/tasks'+(next.size?'?'+next:''));};
 const change=useChange();
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const d=query.data,b=d.buckets;
 // Without a chosen view, open the most urgent non-empty one.
 const view=fallback??(b.overdue?'overdue':b.today?'today':'open');
 const words=q.toLowerCase().split(/\s+/).filter(Boolean);
 const shown=d.items.filter(t=>(closed||view==='open'||t.bucket===view)&&(!role||t.role===role)&&(!source||t.source===source)&&words.every(w=>(t.title+' '+(t.product?.name??'')+' '+(t.product?.code??'')).toLowerCase().includes(w)));
 const writable=user.permissions.includes('tasks.write');
 const pickable=shown.slice(0,limit).filter(t=>writable&&t.can_update&&(t.status==='open'||t.status==='in_progress'));
 const chosen=pickable.filter(t=>selected.includes(t.id));
 const bulk=async(status:string)=>{let ok=0,failed=0;for(const t of chosen.filter(t=>status!=='in_progress'||t.status==='open')){try{await api('/tasks/'+t.id,'PATCH',{version:t.version,status});ok++;}catch{failed++;}}
  setSelected([]);setResult(`Изменено задач: ${ok}${failed?`, не удалось: ${failed} — обновите страницу и попробуйте снова`:''}`);await query.refetch();};
 const count=(key:string)=>key==='open'?d.items.length:key==='closed'?null:b[key as Bucket];
 return <>
 <div className="fat-chips" role="group" aria-label="Срок">{VIEWS.map(v=>{const n=closed?(v.key==='closed'?d.items.length:null):count(v.key);return <button key={v.key} aria-pressed={view===v.key} onClick={()=>set('view',v.key)}>{v.label}{n!==null&&n!==undefined?` · ${n}`:''}</button>;})}</div>
 <div className="fat-filters">
  <label>Поиск<input type="search" defaultValue={q} key={q} placeholder="Название или товар" onKeyDown={e=>{if(e.key==='Enter')set('q',e.currentTarget.value.trim());}} onBlur={e=>{if(e.currentTarget.value.trim()!==q)set('q',e.currentTarget.value.trim());}}/></label>
  {d.roles.length>1&&<label>Роль<select value={role} onChange={e=>set('role',e.target.value)}><option value="">Все роли</option>{d.roles.map(r=><option key={r.key} value={r.key}>{r.name} · {r.count}</option>)}</select></label>}
  <label>Откуда<select value={source} onChange={e=>set('source',e.target.value)}><option value="">Все источники</option>{d.sources.map(s=><option key={s.key} value={s.key}>{s.name} · {s.count}</option>)}</select></label>
  <Link href="/tasks/approvals">Согласования</Link>
 </div>
 {result&&<p className="fat-notice" role="status">{result}</p>}
 {change.error&&<ErrorState error={change.error}/>}
 {chosen.length>0&&<div className={styles.bulk}><span>Выбрано: {chosen.length}</span>{chosen.some(t=>t.status==='open')&&<Button onClick={()=>void bulk('in_progress')}>Взять в работу</Button>}<Button variant="secondary" onClick={()=>void bulk('cancelled')}>Отменить</Button><Button variant="secondary" onClick={()=>setSelected([])}>Снять выбор</Button></div>}
 {shown.length?<section className="fat-panel fat-flush">
  {pickable.length>1&&<label className={styles.all}><input type="checkbox" checked={chosen.length===pickable.length} onChange={e=>setSelected(e.target.checked?pickable.map(t=>t.id):[])}/>Выбрать все на экране</label>}
  <ul className={styles.list}>{shown.slice(0,limit).map(t=>{const pick=pickable.includes(t);return <li key={t.id} className={styles.item}>
   {pick?<input type="checkbox" aria-label={'Выбрать: '+t.title} checked={selected.includes(t.id)} onChange={e=>setSelected(s=>e.target.checked?[...s,t.id]:s.filter(x=>x!==t.id))}/>:<span/>}
   <div className={styles.body}><Link href={'/tasks/'+t.id} className={styles.title} title={t.title}>{t.priority==='high'&&!t.automatic&&<span className={styles.high} title="Высокий приоритет" aria-label="Высокий приоритет">!</span>}{t.title}</Link>
    <small className={styles.meta}><Badge tone={tone(t)}>{t.status==='open'&&t.bucket==='overdue'?due(t):t.status_name}</Badge>
     {t.product&&<Link href={'/products/'+t.product.id}>{t.product.name}</Link>}<span>{t.role_name}{t.assignee_name?' · '+t.assignee_name:''}</span><span>{t.source_name}</span>{!(t.status==='open'&&t.bucket==='overdue')&&<span>{due(t)}</span>}</small></div>
   <div className={styles.actions}>{t.href&&<Link className="fat-button fat-button-secondary" href={t.href}>{t.link_label}</Link>}{writable&&t.can_update&&t.next&&<Button variant="secondary" disabled={change.isPending} onClick={()=>change.mutate({task:t,status:t.next!})}>{ACTION[t.next]}</Button>}</div>
  </li>;})}</ul>{shown.length>limit&&<div className={styles.more}><Button variant="secondary" onClick={()=>setLimit(l=>l+PAGE)}>Показать ещё {Math.min(PAGE,shown.length-limit)} из {shown.length-limit}</Button></div>}</section>
 :<EmptyState title={closed?`За ${d.closed_days} дней закрытых задач нет`:view==='overdue'&&!role&&!source&&!q?'Просроченных задач нет':'Задач с такими условиями нет'} description={closed?'Здесь появятся задачи, которые закрыли люди или правила.':'Выберите другой срок, роль или источник.'}/>}
 {d.more&&<p className="fat-muted fat-footnote">Показаны первые {d.items.length} задач.</p>}
 {closed&&<p className="fat-muted fat-footnote">Закрытые и отменённые за {d.closed_days} дней. Задачи от правил закрываются сами, когда причины больше нет: товар появился на складе, загрузка восстановилась.</p>}
 </>;}
type Template={code:string;title:string;role:string;calendar_sla_minutes:number;checklist:{key:string;label:string}[]};
// A free task, or one from a template that brings its steps and role.
function CreateTask({onCreated}:{onCreated:()=>void}){const user=useSession();const form=useForm<z.infer<typeof schema>>({resolver:zodResolver(schema),defaultValues:{title:'',role:user.roles[0],priority:'normal',due_days:2}});
 const templates=useQuery({queryKey:['task-templates'],queryFn:()=>api<{rows:Template[]}>('/task-types')});const [code,setCode]=useState('');
 const roles=Object.entries(roleNames).filter(([role])=>user.roles.some(r=>r==='admin'||r==='head')||user.roles.includes(role));
 const usable=(templates.data?.rows??[]).filter(t=>roles.some(([role])=>role===t.role)).sort((a,b)=>a.title.localeCompare(b.title,'ru'));
 const template=usable.find(t=>t.code===code);
 const pick=(next:string)=>{setCode(next);const t=usable.find(x=>x.code===next);if(t){form.setValue('title',t.title);form.setValue('role',t.role);form.setValue('due_days',Math.max(1,Math.round(t.calendar_sla_minutes/1440)));}};
 const mutation=useMutation({mutationFn:(body:z.infer<typeof schema>)=>template?api('/task-types/'+template.code+'/create','POST',{title:body.title,due_minutes:body.due_days*1440}):api('/tasks','POST',body),onSuccess:onCreated});
 return <form onSubmit={form.handleSubmit(body=>mutation.mutate(body))}>
  {usable.length>0&&<label>Шаблон<select value={code} onChange={e=>pick(e.target.value)}><option value="">Без шаблона</option>{usable.map(t=><option key={t.code} value={t.code}>{t.title}</option>)}</select></label>}
  {template&&<div className="fat-muted"><strong>Шаги из шаблона</strong><ol style={{margin:'4px 0 0',paddingLeft:20}}>{template.checklist.map(s=><li key={s.key}>{s.label}</li>)}</ol></div>}
  <label>Название<input {...form.register('title')} maxLength={200}/></label>{form.formState.errors.title&&<p role="alert">{form.formState.errors.title.message}</p>}
  <label>Исполнитель по роли<select {...form.register('role')}>{roles.filter(([key])=>!template||key===template.role).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
  <label>Срок, дней<input type="number" {...form.register('due_days',{valueAsNumber:true})} min={1} max={365}/></label>
  {!template&&<label>Приоритет<select {...form.register('priority')}><option value="normal">Обычный</option><option value="high">Высокий</option></select></label>}
  {mutation.error&&<ErrorState error={mutation.error}/>}<Button disabled={mutation.isPending} type="submit">Создать</Button></form>;}
function TaskDetail({id}:{id:string}){const user=useSession();
 const query=useQuery({queryKey:['task',id],queryFn:()=>api<Detail>('/v2/tasks/'+id)});
 const change=useChange();
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error}/>;
 const task=query.data;
 const transitions:Record<string,string[]>={open:['in_progress','cancelled'],in_progress:['waiting','done','cancelled'],waiting:['in_progress',...(user.permissions.includes('tasks.approve')?['done']:[]),'cancelled']};
 return <>
 <section className="fat-panel"><h2>{task.priority==='high'&&!task.automatic&&<span className={styles.high} title="Высокий приоритет" aria-label="Высокий приоритет">!</span>}{task.title}</h2>
  <p><Badge tone={tone(task)}>{task.status_name}</Badge>{task.bucket==='overdue'&&<> <Badge tone="error">{due(task)}</Badge></>}</p>
  <dl className="fat-detail">
   <div><dt>Роль</dt><dd>{task.role_name}{task.assignee_name?' · '+task.assignee_name:''}</dd></div>
   <div><dt>Срок</dt><dd>{timestamp(task.due_at)}</dd></div>
   <div><dt>Откуда</dt><dd>{task.source_name}</dd></div>
   <div><dt>Создана</dt><dd>{timestamp(task.created_at)}</dd></div>
   {task.product&&<div><dt>Товар</dt><dd><Link href={'/products/'+task.product.id}>{task.product.name}</Link></dd></div>}
   <div><dt>Приоритет</dt><dd>{task.priority==='high'?'Высокий':'Обычный'}</dd></div>
  </dl>
  <TaskEdit key={task.version} task={task} manager={user.permissions.includes('team.write')} roleName={task.role_name}/>
  <TaskChecklist task={task} writable={user.permissions.includes('tasks.write')}/>
  {task.context&&<div className={styles.context}><h3>Почему эта задача</h3>
   {task.context.facts.length>0&&<dl className="fat-detail">{task.context.facts.map(f=><div key={f.label}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>}
   {task.context.quote&&<blockquote className="fat-quote">{task.context.quote}</blockquote>}
   {task.context.lines.length>0&&<>{task.context.title&&<strong>{task.context.title}</strong>}<ul>{task.context.lines.map(l=><li key={l}>{l}</li>)}</ul></>}
  </div>}
  {task.related.length>0&&task.product&&<div className={styles.related}><h3>Ещё по товару «{task.product.name}»</h3><ul>{task.related.map(r=><li key={r.id}><Link href={'/tasks/'+r.id}>{r.title}</Link><small>{r.source_name} · {r.role_name} · {r.bucket==='overdue'?<span className="fat-negative">{r.overdue_days?`просрочена на ${r.overdue_days} дн.`:'просрочена сегодня'}</span>:'срок '+timestamp(r.due_at)}</small></li>)}</ul></div>}
  {change.error&&<ErrorState error={change.error}/>}
  <div className={'fat-row '+styles.detailActions}>{task.href&&<Link className="fat-button fat-button-primary" href={task.href}>Открыть: {task.link_label}</Link>}
   {task.can_update&&user.permissions.includes('tasks.write')&&(transitions[task.status]??[]).map(status=><Button key={status} variant="secondary" disabled={change.isPending} onClick={()=>change.mutate({task,status})}>{ACTION[status]}</Button>)}</div>
  {task.automatic&&(task.status==='open'||task.status==='in_progress')&&<p className="fat-muted">Задачу создало правило. Она закроется сама, когда причины не станет, — закрывать вручную не обязательно.</p>}
 </section>
 {task.history.length>0&&<section className="fat-panel"><h2>История</h2><ul className="fat-list">{task.history.map((h,i)=><li key={i}>{h.from?`${h.from} → ${h.to}`:h.to}<small className={styles.meta}><span>{timestamp(h.at)}</span><span>{h.how}</span></small></li>)}</ul></section>}
 <TaskTime id={task.id}/>
 <section className="fat-panel"><h2>Обсуждение</h2><DiscussionThread kind="task" identity={task.id} user={user}/></section>
 </>;}
