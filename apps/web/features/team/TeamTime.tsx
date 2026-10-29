'use client';
import {useMemo} from 'react';
import Link from 'next/link';
import {usePathname,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,BarChart,Bar,XAxis,YAxis,Tooltip,CartesianGrid} from 'recharts';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {hm} from '../tasks/TaskTime';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {responseHelpContext} from '../../lib/contextHelp';
type Group={minutes:number;tasks:number};
type Report={days:number;start:string;end:string;scope:'all'|'own';total:number;entries:number;tasks:number;people:(Group&{who:string})[];kinds:(Group&{kind:string})[];
 top:{id:string;title:string;open:boolean;status:string|null;minutes:number}[];daily:{day:string;minutes:number}[]};
const PERIODS=[7,30,90];
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
/** Share of the total, in whole percent; «меньше 1 %» rather than a misleading zero. */
export function share(part:number,total:number){if(!total||!part)return '—';const p=part*100/total;return p<1?'меньше 1 %':Math.round(p)+' %';}
type TimeRow={name:string;minutes:number;tasks:number};
/** Time by person or by kind of work; the share is of the period's total. */
function timeColumns(first:string,total:number):ColumnDef<TimeRow>[]{return [
 {id:'name',header:first,accessorKey:'name'},
 {id:'minutes',header:'Время',accessorKey:'minutes',meta:{numeric:true,help:{id:'team-team-time.c80d7e81'}},cell:({row:{original:r}})=>hm(r.minutes)},
 {id:'share',header:'Доля',accessorKey:'minutes',meta:{numeric:true,help:{id:'team-team-time.4afa2a08'}},cell:({row:{original:r}})=>share(r.minutes,total)},
 {id:'tasks',header:'Задач',accessorKey:'tasks',meta:{numeric:true,help:{id:'team-team-time.56c9e82e'}},cell:({row:{original:r}})=>number(r.tasks)},
 {id:'average',header:'В среднем на задачу',accessorFn:r=>r.minutes/r.tasks,meta:{numeric:true,help:{id:'team-team-time.2102be94'}},cell:({row:{original:r}})=>hm(Math.round(r.minutes/r.tasks))},
];}
function Rows({rows,total,first}:{rows:TimeRow[];total:number;first:string}){const columns=useMemo(()=>timeColumns(first,total),[first,total]);
 return <section className="fat-panel fat-flush"><DataTable data={rows} columns={columns} label="Учёт времени команды" stickyColumn="name" cards="sales" stickyHeader={false} rowId={r=>r.name}/></section>;}
/** Where the team's hours go: recorded time by person, by kind of work and the longest tasks. */
export function TeamTime({period:asked}:{period?:string}){const user=useSession(),path=usePathname(),router=useRouter();
 const days=PERIODS.includes(Number(asked))?Number(asked):30;
 const query=useQuery({queryKey:['team-time',days],queryFn:()=>api<Report>('/v2/tasks/time?days='+days)});
 const tabs=routes.filter(i=>(i.href==='/team'||i.href.startsWith('/team/'))&&allowed(i,user.permissions)).map(i=>i.href==='/team'?{...i,label:'Роли и задачи'}:i);
 const header=<EntityHeader title="Время команды" description="Сколько времени уходит на задачи: по сотрудникам, по видам работы и самые долгие задачи"/>;
 const period=<div className="fat-chips" role="group" aria-label="Период">{PERIODS.map(p=><button key={p} className="fat-control" aria-pressed={p===days} onClick={()=>router.replace(path+'?days='+p)}>{p} дней</button>)}</div>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/>{period}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/>{period}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,own=d.scope==='own';
 if(!d.entries)return <>{header}<Tabs active={path} items={tabs}/>{period}<EmptyState title="Время не записано" description={`За ${d.days} дней ${own?'вы не записывали':'никто не записывал'} время по задачам. Записать его можно в карточке задачи — блок «Время».`} href="/tasks" label="Открыть задачи"/></>;
 return <>{header}<Tabs active={path} items={tabs}/>{period}
  {own&&<p className="fat-notice">Здесь только ваше время. Время всей команды видят руководитель и администратор.</p>}
  <KpiRow items={[
   {label:`Записано за ${d.days} дней`,help:{id:'team.measured',context:{value:d.total,unit:'number',source:'Минуты зарегистрированной работы'}} as const,value:hm(d.total),note:`≈ ${hm(Math.round(d.total/d.days))} в день`},
   {label:'Задач',help:{id:'team-team-time.56c9e82e',context:{value:d.tasks,unit:'number'}} as const,value:number(d.tasks),note:`в среднем ${hm(Math.round(d.total/d.tasks))} на задачу`},
   {label:'Записей',help:{id:'team-team-time.c11d65c1',context:{value:d.entries,unit:'number'}} as const,value:number(d.entries),note:own?'ваших':`от ${d.people.length} сотрудников`},
  ]} help={{id:'team-team-time.block',context:{...responseHelpContext(d),since:d.start,until:d.end}}}/>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'team-team-time.680deaa8'}}>Время по дням, часов</HelpHeading><div className="fat-chart fat-chart-small"><ResponsiveContainer width="100%" height="100%"><BarChart data={d.daily.map(x=>({day:short(x.day),hours:Math.round(x.minutes/6)/10}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="var(--chart-grid)"/><XAxis dataKey="day" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={40}/><Tooltip/><Bar dataKey="hours" name="Часов" fill="var(--chart-1)" radius={[3,3,0,0]}/></BarChart></ResponsiveContainer></div></section>
  {!own&&<><HelpHeading as="h2" help={{id:'team-team-time.840676cf'}} className="fat-section-title">По сотрудникам</HelpHeading><Rows rows={d.people.map(p=>({...p,name:p.who}))} total={d.total} first="Сотрудник"/></>}
  <HelpHeading as="h2" help={{id:'team-team-time.a5316506'}} className="fat-section-title">По видам работы</HelpHeading><Rows rows={d.kinds.map(k=>({...k,name:k.kind}))} total={d.total} first="Вид работы"/>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'team-team-time.d86dafea'}}>Дольше всего</HelpHeading><ul className="fat-list">{d.top.map(t=><li key={t.id}>{t.open?<Link className="fat-link" href={'/tasks/'+t.id}>{t.title}</Link>:t.title}<small>{hm(t.minutes)}{t.status==='done'?' · закрыта':t.status==='cancelled'?' · отменена':''}</small></li>)}</ul></section>
  <p className="fat-muted fat-footnote">По записям времени в карточках задач с {short(d.start)} по {short(d.end)}. Учтено только записанное время — задачи, где время не записали, здесь не видны.</p>
 </>;}
