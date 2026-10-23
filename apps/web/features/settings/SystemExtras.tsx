'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedForm} from '../../ui/FormGuard';
import {number} from '../../lib/format';
import {Badge,Button,ErrorState,Skeleton} from '../../ui';
import styles from './System.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
type Bucket={upper_bound_ms:number|null;count:number};
type Series={method:string;route_template:string;status_class:string;count:number;latency_mean_ms:number};
type Metrics={since:string;no_data:boolean;recorded_requests:number;latency_mean_ms:number|null;latency_buckets:Bucket[];series:Series[]};
type Policy={enabled:boolean;days:number;batch_size:number;version:number};
type Cleanup={policy:Policy;executions:{id:string;cutoff:string;deleted_count:number;selected_count:number}[]};
type Plan={id:string;cutoff:string;policy_version:number;eligible_count:number;selected_count:number;version:number};
const AREAS:[string,string][]=[['/v2/products','Товары'],['/v2/sales','Продажи'],['/v2/supply','Закупки и склад'],['/v2/finance','Финансы'],['/v2/tasks','Задачи'],['/v2/team','Команда'],['/v2/settings','Настройки'],['/v2/me','Главная'],['/marketplace','Площадки']];
/** Which part of the system a request path belongs to, in words. */
export function area(path:string){return AREAS.find(([p])=>path.startsWith(p))?.[1]??'Прочее';}
const ms=(x:number)=>x<1000?Math.round(x)+' мс':(x/1000).toLocaleString('ru-RU',{maximumFractionDigits:1})+' с';
/** Speed of answers since the last restart: how fast, what failed on the server, what is slowest. */
export function speed(m:Metrics){const slow=m.latency_buckets.filter(b=>b.upper_bound_ms===null||b.upper_bound_ms>1000).reduce((s,b)=>s+b.count,0);
 const server=m.series.filter(s=>s.status_class==='5xx').reduce((s,x)=>s+x.count,0);
 const merged=new Map<string,{path:string;count:number;sum:number}>();for(const s of m.series){const k=s.method+' '+s.route_template,x=merged.get(k)??{path:k,count:0,sum:0};x.count+=s.count;x.sum+=s.latency_mean_ms*s.count;merged.set(k,x);}
 const slowest=[...merged.values()].filter(x=>x.count>=3).map(x=>({path:x.path,count:x.count,mean:x.sum/x.count})).sort((a,b)=>b.mean-a.mean).slice(0,5);
 return {slow,server,slowest};}
const when=(x:string)=>new Date(x.endsWith('Z')||x.includes('+')?x:x+'Z').toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
export function Speed(){const query=useQuery({queryKey:['request-metrics'],queryFn:()=>api<Metrics>('/request-metrics')});
 return <section data-ui="panel" className={styles.panel} data-help-anchor><HelpHeading as="h2" help={{id:'settings-system-extras.a2cd1f72'}}>Скорость ответов</HelpHeading>
  {query.isPending?<Skeleton/>:query.error||!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data.no_data?<p className="fat-muted">С последнего перезапуска запросов ещё не было.</p>:(()=>{const m=query.data,s=speed(m);
   return <><p>С {when(m.since)} обработано {number(m.recorded_requests)} запросов, в среднем за {ms(m.latency_mean_ms??0)}. {s.slow?`Дольше секунды — ${number(s.slow)}.`:'Дольше секунды не было ни одного.'}</p>
    {s.server>0?<p><Badge tone="error">Сбои сервера: {number(s.server)}</Badge> Это ошибки на нашей стороне — их стоит разобрать по журналу сервера.</p>:<p className="fat-muted">Сбоев на сервере не было.</p>}
    {s.slowest.length>0&&<details><summary>Самые медленные экраны и действия</summary><ul className={styles.types}>{s.slowest.map(x=><li key={x.path}>{area(x.path.split(' ')[1])} · {ms(x.mean)} в среднем · {number(x.count)} раз <code>{x.path}</code></li>)}</ul></details>}
    <p className="fat-muted">Считается с последнего перезапуска сервера и только по вашей организации.</p></>;})()}
 </section>;}
/** Cleaning up the service log of background cycles: how long to keep it and removing what is older, in batches. */
export function Cleanup({write}:{write:boolean}){const client=useQueryClient();const [plan,setPlan]=useState<Plan|null>(null);const [key,setKey]=useState(()=>crypto.randomUUID());const [done,setDone]=useState<number|null>(null);
 const query=useQuery({queryKey:['retention'],queryFn:()=>api<Cleanup>('/retention')});
 const look=useMutation({mutationFn:()=>api<Plan>('/retention/preview','POST'),onSuccess:p=>{setPlan(p);setDone(null);setKey(crypto.randomUUID());}});
 const run=useMutation({mutationFn:()=>api<{deleted_count:number}>('/retention/plans/'+plan!.id+'/execute','POST',{version:plan!.version,policy_version:plan!.policy_version,idempotency_key:key}),
  onSuccess:r=>{setDone(r.deleted_count);setPlan(null);void client.invalidateQueries({queryKey:['retention']});void client.invalidateQueries({queryKey:['queue-health']});}});
 return <section data-ui="panel" className={styles.panel} data-help-anchor><HelpHeading as="h2" help={{id:'settings-system-extras.0cccf20f'}}>Служебная история</HelpHeading>{query.error&&query.data&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {query.isPending?<Skeleton/>:!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:(()=>{const p=query.data.policy;
   return <><p>Фоновая обработка записывает каждый свой цикл. Записи старше {p.days} дн. можно удалить — на работу системы это не влияет, журнал действий сотрудников не затрагивается.</p>
    {!p.enabled&&<p className="fat-muted">Удаление выключено — включите его в настройках ниже.</p>}
    {done!==null&&<p role="status" className={styles.saved}>Удалено записей: {number(done)}.</p>}
    {plan?<p>Старше {when(plan.cutoff)}: {number(plan.eligible_count)} записей. {plan.eligible_count?`За раз удалим ${number(plan.selected_count)}.`:'Удалять нечего.'}</p>:null}
    <div className="fat-row"><Button variant="secondary" disabled={look.isPending} onClick={()=>look.mutate()}>Найти старые записи</Button>
     {write&&p.enabled&&plan&&plan.selected_count>0&&<Button disabled={run.isPending} onClick={()=>run.mutate()}>Удалить {number(plan.selected_count)}</Button>}</div>
    {(look.error||run.error)&&<ErrorState error={look.error??run.error}/>}
    {query.data.executions.length>0&&<details><summary>Удаляли раньше</summary><ul className={styles.types}>{query.data.executions.slice(0,10).map(e=><li key={e.id}>старше {when(e.cutoff)} · удалено {number(e.deleted_count)}</li>)}</ul></details>}
    {write&&<details><summary>Настройки удаления</summary><PolicyForm p={p} done={()=>{setPlan(null);void client.invalidateQueries({queryKey:['retention']});}}/></details>}</>;})()}
 </section>;}
function PolicyForm({p,done}:{p:Policy;done:()=>void}){const [basis,setBasis]=useState(p);const [v,setV]=useState({enabled:p.enabled,days:String(p.days),batch:String(p.batch_size)});
 const days=Number(v.days),batch=Number(v.batch),ok=Number.isInteger(days)&&days>=7&&days<=3650&&Number.isInteger(batch)&&batch>=1&&batch<=1000;
 const save=useMutation({mutationFn:()=>api<Policy>('/retention/policy','PUT',{version:basis.version,enabled:v.enabled,days,batch_size:batch}),onSuccess:row=>{setBasis(row);done()}});
 return <GuardedForm draft={v} clean={v.enabled===basis.enabled&&days===basis.days&&batch===basis.batch_size} busy={save.isPending} error={save.error} reviewHref="/settings/system" className={styles.settings} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <label><input type="checkbox" checked={v.enabled} onChange={e=>setV({...v,enabled:e.target.checked})}/> Разрешить удаление</label>
  <div className={styles.grid}><label>Хранить, дней<input type="number" min={7} max={3650} value={v.days} onChange={e=>setV({...v,days:e.target.value})} required/></label>
   <label>Удалять за раз, записей<input type="number" min={1} max={1000} value={v.batch} onChange={e=>setV({...v,batch:e.target.value})} required/></label></div>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={!ok||save.isPending}>Сохранить</Button></GuardedForm>;}
