'use client';
import {ListToolbar} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {useRouter} from 'next/navigation';
import {useMutation,useQuery} from '@tanstack/react-query';
import {PagedEmployeePicker,type EmployeeSelection} from '../../components/PagedEmployeePicker';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import {useNotice} from '../../ui/Toast';
import list from '../products/Pipeline.module.css';
import own from './TaskTime.module.css';
type Template={code:string;title:string;role:string;calendar_sla_minutes:number;checklist:{key:string;label:string}[];autoclose_criterion:string;automatic_resolution_supported:boolean};
/** A template's deadline in words: 1440 minutes → «1 день». */
export function term(minutes:number){const d=Math.max(1,Math.round(minutes/1440)),t=d%10,h=d%100;return d+' '+(t===1&&h!==11?'день':t>=2&&t<=4&&(h<12||h>14)?'дня':'дней');}
/** Standard tasks: who does them, by when, which steps and when they count as done — and a quick way to start one. */
export function Templates(){const user=useSession();const [role,setRole]=useState(''),[search,setSearch]=useState('');const [pick,setPick]=useState<Template|null>(null);
 const query=useQuery({queryKey:['task-templates'],queryFn:()=>api<{rows:Template[]}>('/task-types')});
 const header=<EntityHeader title="Шаблоны" description="Повторяющаяся работа с готовыми шагами: кто делает, за какой срок и когда задача считается выполненной" action={<Link className="fat-button fat-button-secondary" href="/tasks">Все задачи</Link>}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const rows=query.data.rows,manager=user.roles.some(r=>r==='head'||r==='admin'),write=user.permissions.includes('tasks.write');
 if(!rows.length)return <>{header}<EmptyState title="Типовых задач для вашей роли нет" description="Задачи можно ставить и без шаблона на экране задач."/></>;
 const roles=[...new Set(rows.map(r=>r.role))].sort((a,b)=>(roleNames[a]??a).localeCompare(roleNames[b]??b,'ru'));
 const shown=rows.filter(r=>(!role||r.role===role)&&textMatches(search,r.title,roleNames[r.role]??r.role,r.code,...r.checklist.map(s=>s.label))).sort((a,b)=>(roleNames[a.role]??a.role).localeCompare(roleNames[b.role]??b.role,'ru')||a.title.localeCompare(b.title,'ru'));
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <ListToolbar label="Поиск типовой задачи" placeholder="Название, исполнитель или шаг" search={search} onSearch={setSearch} view={role} onView={setRole} viewLabel="Исполнитель" views={[["","Все роли",rows.length],...roles.map(r=>[r,roleNames[r]??r,rows.filter(x=>x.role===r).length] as const)]} shown={shown.length} total={rows.length} initialView="" reset={()=>{setSearch('');setRole('')}}/>
  {shown.length?<ul className={list.list}>{shown.map(t=><li key={t.code} className={list.item}><div className={list.body}>
   <div className={list.head}><strong>{t.title}</strong>{t.automatic_resolution_supported&&<Badge tone="success">Ставит и закрывает система</Badge>}</div>
   <small className={list.meta}><span>{roleNames[t.role]??t.role}</span><span>срок {term(t.calendar_sla_minutes)}</span><span>шагов: {t.checklist.length}</span></small>
   <p className={list.next}>{t.checklist.map(s=>s.label).join(' → ')}. Готово, когда: {t.autoclose_criterion.charAt(0).toLowerCase()+t.autoclose_criterion.slice(1)}.</p></div>
   <div className={list.actions}>{write&&(manager||user.roles.includes(t.role))&&<Button variant="secondary" onClick={()=>setPick(t)}>Поставить задачу</Button>}</div></li>)}</ul>:<EmptyState title="Типовые задачи не найдены" description="Измените поиск или выберите все роли." action={<Button variant="secondary" onClick={()=>{setSearch('');setRole('')}}>Сбросить фильтры</Button>}/>}
  <p className="fat-muted fat-footnote">Сроки — начальные значения, команда может их уточнить при постановке. Задачи, которые ставит система, закрываются сами, когда причины больше нет; задачи, поставленные вручную по шаблону, закрывает человек.</p>
  <Dialog open={!!pick} onOpenChange={o=>{if(!o)setPick(null);}} title={pick?.title??''}>{pick&&<Start t={pick}/>}</Dialog>
 </>;}
function Start({t}:{t:Template}){const user=useSession(),[employee,setEmployee]=useState<EmployeeSelection|null>(null);const router=useRouter(),[created,setCreated]=useState<string|null>(null),[notice,inline]=useNotice();const [v,setV]=useState({title:t.title,days:String(Math.max(1,Math.round(t.calendar_sla_minutes/1440)))});
 const days=Number(v.days),ok=v.title.trim().length>=3&&Number.isInteger(days)&&days>=1&&days<=365;
 const save=useMutation({mutationFn:()=>api<{id:string}>('/task-types/'+t.code+'/create','POST',{title:v.title.trim(),due_minutes:days*1440,...(employee?{assignee_id:employee.id}:{})}),onSuccess:r=>{setCreated(r.id);notice('Задача создана.',{href:'/tasks/'+r.id,label:'Открыть задачу'})}});
 useEffect(()=>{if(created)router.push('/tasks/'+created)},[created,router]);
 if(created)return inline;
 const status=(save.error as {status?:number}|null)?.status,locked=save.isPending||!!save.error&&(!status||status===408||status>=500);
 return <><GuardedForm draft={{v,employee}} busy={save.isPending} error={save.error} reviewHref={"/tasks"} unsafeCreate={true} className={own.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <p className="fat-muted">Исполнитель — {roleNames[t.role]??t.role}. Шаги появятся в задаче чек-листом.</p>
  <p className="fat-muted">Будет создана одна задача: {v.title.trim()||'без названия'} · {employee?.name??'очередь роли'} · календарный срок {days||'—'} дн. · шагов {t.checklist.length}.</p>
  <label>Название<input value={v.title} onChange={e=>setV({...v,title:e.target.value})} required minLength={3} maxLength={200} placeholder="Например: с указанием товара или поставщика"/></label>
  <HelpField help={{id:'tasks.duration'}}>Срок, дней<input type="number" min={1} max={365} value={v.days} onChange={e=>setV({...v,days:e.target.value})} required/></HelpField>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={!ok||save.isPending}>Поставить</Button></GuardedForm>{user.permissions.includes('team.read')&&<PagedEmployeePicker user={user} role={t.role} value={employee} onChange={setEmployee} label="Исполнитель типовой задачи" scopeKey={t.code} disabled={locked}/>}<p className="fat-muted">Шаблон создаёт задачу без связи с товаром. Для регулярной работы по SKU настройте <Link className="fat-link" href="/tasks/recurring">повторение с товаром</Link>.</p></>;}

import {HelpField} from '../../ui/ContextHelp';
