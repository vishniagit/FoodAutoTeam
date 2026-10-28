'use client';
import Link from 'next/link';
import {useState,type CSSProperties} from 'react';
import {ListTodo,Clock3,Inbox,CheckCheck,Users,Bot,ArrowUpRight,LayoutGrid,Table2} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,BarChart,Bar,XAxis,YAxis,Tooltip,CartesianGrid,Legend} from 'recharts';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext,type HelpId} from '../../lib/contextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Row={key:string;name:string;open:number;overdue:number;oldest_days:number|null;created:number;closed_by_people:number;closed_auto:number;median_hours:number|null};
type Data={days:number;roles:Row[];sources:Row[];daily:{day:string;created:number;closed:number}[];overdue:{id:string;title:string;role:string;role_name:string;days:number;due_at:string}[];
 total:{open:number;overdue:number;created:number;closed_by_people:number;closed_auto:number}};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export function hours(value:number|null){if(value===null)return '—';if(value<1)return 'меньше часа';if(value<48)return number(Math.round(value))+' ч';return number(Math.round(value/24))+' дн.';}
/** Per role or source, sortable, with the sum of the counts under the table. */
function Table({rows,first,link}:{rows:Row[];first:string;link?:boolean}){
 const sum=(key:'open'|'overdue'|'created'|'closed_by_people'|'closed_auto')=>number(rows.reduce((t,r)=>t+r[key],0));
 const count=(key:'open'|'created'|'closed_by_people'|'closed_auto',header:string,help:HelpId):ColumnDef<Row>=>({id:key,header,accessorKey:key,meta:{numeric:true,help:{id:help}},cell:({row:{original:r}})=>number(r[key]),footer:()=>sum(key)});
 const columns:ColumnDef<Row>[]=[
  {id:'name',header:first,accessorKey:'name',cell:({row:{original:r}})=>link&&r.open?<Link className="fat-link" href={'/tasks?role='+r.key}>{r.name}</Link>:r.name,footer:'Всего'},
  count('open','Открыто','team-workload.8ee7d78a'),
  {id:'overdue',header:'Просрочено',accessorKey:'overdue',meta:{numeric:true,help:{id:'team-workload.e978d577'}},cell:({row:{original:r}})=>r.overdue?<Badge tone="error">{r.overdue}</Badge>:<span className="fat-muted">0</span>,footer:()=>sum('overdue')},
  {id:'oldest',header:'Самая старая',accessorFn:r=>r.open?r.oldest_days??-1:-1,meta:{numeric:true,help:{id:'team-workload.9de3c6c4'}},cell:({row:{original:r}})=>r.open&&r.oldest_days!==null?(r.oldest_days?number(r.oldest_days)+' дн.':'меньше дня'):'—'},
  count('created','Поступило','team-workload.95f75574'),
  count('closed_by_people','Закрыли люди','team-workload.3778e52c'),
  count('closed_auto','Закрылись сами','team-workload.4ae7eefe'),
  {id:'median',header:'Время до закрытия',accessorFn:r=>r.median_hours??Infinity,meta:{numeric:true,help:{id:'team-workload.92da3729'}},cell:({row:{original:r}})=>hours(r.median_hours)},
 ];
 return <section className="fat-panel fat-flush"><DataTable data={rows} columns={columns} label={first==='Роль'?'Нагрузка команды по ролям':'Нагрузка команды по источникам'} stickyColumn="name" cards="sales" stickyHeader={false}/></section>;}
function Breakdown({rows,title,first,link}:{rows:Row[];title:string;first:string;link?:boolean}){
 const [view,setView]=useState<'tiles'|'table'>('tiles');
 return <><div className={styles.toolbar}><h2>{title}</h2><div className={styles.view} role="group" aria-label={'Вид данных: '+title}><button className="fat-control" type="button" aria-pressed={view==='tiles'} onClick={()=>setView('tiles')}><LayoutGrid size={16} aria-hidden="true"/>Карточки</button><button className="fat-control" type="button" aria-pressed={view==='table'} onClick={()=>setView('table')}><Table2 size={16} aria-hidden="true"/>Таблица</button></div></div>{view==='table'?<Table rows={rows} first={first} link={link}/>:<section className={`${styles.grid} ${styles.compactGrid}`} aria-label={title}>{rows.map((r,index)=><article data-ui="record-card" key={r.key} className={styles.card} data-tone={r.overdue?'rose':link?'violet':'blue'} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}><div className={styles.cardHead}><span className={styles.icon}>{link?<Users size={21} aria-hidden="true"/>:<Bot size={21} aria-hidden="true"/>}</span><Badge tone={r.overdue?'error':'neutral'}>{r.overdue?'Есть просрочки':'Без просрочек'}</Badge></div><h3>{r.name}</h3><dl className={styles.cardNumbers}><div><dt>Открыто<ContextHelp help={{id:'team-workload.8ee7d78a'}}/></dt><dd>{number(r.open)}</dd></div><div><dt>Просрочено<ContextHelp help={{id:'team-workload.e978d577'}}/></dt><dd>{number(r.overdue)}</dd></div><div><dt>Поступило<ContextHelp help={{id:'team-workload.95f75574'}}/></dt><dd>{number(r.created)}</dd></div></dl><div className={styles.facts}><div data-help-anchor><span>Самая старая задача<ContextHelp help={{id:'team-workload.fact-bde19498'}}/></span><strong>{r.open&&r.oldest_days!==null?(r.oldest_days?number(r.oldest_days)+' дн.':'меньше дня'):'—'}</strong></div><div data-help-anchor><span>Время до закрытия<ContextHelp help={{id:'team-workload.fact-92da3729'}}/></span><strong>{hours(r.median_hours)}</strong></div></div><details className={styles.disclosure}><summary>Закрытие задач</summary><dl className={styles.cardNumbers}><div><dt>Закрыли люди<ContextHelp help={{id:'team-workload.3778e52c'}}/></dt><dd>{number(r.closed_by_people)}</dd></div><div><dt>Закрылись сами<ContextHelp help={{id:'team-workload.4ae7eefe'}}/></dt><dd>{number(r.closed_auto)}</dd></div></dl></details>{link&&r.open>0&&<div className={styles.cardFooter}><Link className="fat-button fat-button-secondary" href={'/tasks?role='+encodeURIComponent(r.key)}>Открыть задачи <ArrowUpRight size={16} aria-hidden="true"/></Link></div>}</article>)}</section>}</>;
}
export function Workload(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['team-workload'],queryFn:()=>api<Data>('/v2/team/workload')});
 const tabs=routes.filter(i=>(i.href==='/team'||i.href.startsWith('/team/'))&&allowed(i,user.permissions)).map(i=>i.href==='/team'?{...i,label:'Роли и задачи'}:i);
 const header=<EntityHeader title="Нагрузка" description="Сколько задач приходит к каждой роли, сколько закрывается и что просрочено"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,t=d.total;
 if(!d.roles.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Задач нет" description={`За ${d.days} дней задач не было.`}/></>;
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 {t.created>0&&!t.closed_by_people&&<p className="fat-notice">За {d.days} дней ни одну задачу не закрыл человек: все {number(t.closed_auto)} закрылись сами, когда исчезла причина (товар появился на складе, загрузка восстановилась). Пока за ролями не закреплены сотрудники, задачи никто не берёт в работу — <Link className="fat-link" href="/team">Роли и задачи</Link>.</p>}
 <MetricTiles items={[{label:'Открыто',help:{id:'team-workload.8ee7d78a',context:{value:t.open,unit:'number'}} as const,value:number(t.open),icon:ListTodo,featured:true,note:`у ${d.roles.filter(r=>r.open).length} ролей`},{label:'Просрочено',help:{id:'team-workload.e978d577',context:{value:t.overdue,unit:'number'}} as const,value:number(t.overdue),icon:Clock3,tone:t.overdue?'rose':'mint',note:t.open?Math.round(t.overdue*100/t.open)+' % открытых':'—'},{label:`Поступило за ${d.days} дней`,help:{id:'team.created',context:{value:t.created,unit:'number'}} as const,value:number(t.created),icon:Inbox,tone:'blue',note:'≈ '+number(Math.round(t.created/d.days))+' в день'},{label:'Закрыто',help:{id:'team-workload.fc98a6f2'} as const,value:number(t.closed_by_people+t.closed_auto),icon:CheckCheck,tone:'mint',note:`людьми — ${number(t.closed_by_people)}, сами — ${number(t.closed_auto)}`}]} help={{id:'team-workload.block',context:responseHelpContext(d)}}/>
 <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'team-workload.0275571b'}}>Поступило и закрыто по дням</HelpHeading><div className="fat-chart fat-chart-small"><ResponsiveContainer width="100%" height="100%"><BarChart data={d.daily.map(x=>({...x,day:short(x.day)}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="var(--chart-grid)"/><XAxis dataKey="day" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={40} allowDecimals={false}/><Tooltip/><Legend/><Bar dataKey="created" name="Поступило" fill="var(--chart-1)" radius={[3,3,0,0]}/><Bar dataKey="closed" name="Закрыто" fill="var(--chart-2-soft)" radius={[3,3,0,0]}/></BarChart></ResponsiveContainer></div></section>
 <Breakdown title="По ролям" rows={d.roles} first="Роль" link/>
 <Breakdown title="Откуда задачи" rows={d.sources} first="Источник"/>
 {d.overdue.length>0&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'team-workload.4ea40d6d'}}>Дольше всего просрочены</HelpHeading><ul className="fat-list">{d.overdue.map(o=><li key={o.id}><Link className="fat-link" href={'/tasks/'+o.id}>{o.title}</Link><small>{o.role_name} · срок был {timestamp(o.due_at)}{o.days?` · просрочено на ${o.days} дн.`:''}</small></li>)}</ul></section>}
 <p className="fat-muted fat-footnote">По журналу переходов задач за {d.days} дней. «Закрылись сами» — задачу закрыло правило, потому что причины больше нет; «Время до закрытия» — медиана от создания до закрытия. Срок задачи считается по рабочему календарю.</p>
 </div>;}
