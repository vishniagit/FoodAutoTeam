'use client';
import Link from 'next/link';
import {usePathname,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,BarChart,Bar,XAxis,YAxis,Tooltip,CartesianGrid} from 'recharts';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {EntityHeader,Tabs,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {hm} from '../tasks/TaskTime';
type Group={minutes:number;tasks:number};
type Report={days:number;start:string;end:string;scope:'all'|'own';total:number;entries:number;tasks:number;people:(Group&{who:string})[];kinds:(Group&{kind:string})[];
 top:{id:string;title:string;open:boolean;status:string|null;minutes:number}[];daily:{day:string;minutes:number}[]};
const PERIODS=[7,30,90];
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
/** Share of the total, in whole percent; «меньше 1 %» rather than a misleading zero. */
export function share(part:number,total:number){if(!total||!part)return '—';const p=part*100/total;return p<1?'меньше 1 %':Math.round(p)+' %';}
function Rows({rows,total,first}:{rows:{name:string;minutes:number;tasks:number}[];total:number;first:string}){
 return <section className="fat-panel fat-flush"><div className="fat-table-wrap fat-borderless" style={{borderTop:0}} tabIndex={0} role="region" aria-label="Учёт времени команды"><table className="fat-table fat-sales"><thead><tr><th>{first}</th><th className="fat-num">Время</th><th className="fat-num">Доля</th><th className="fat-num">Задач</th><th className="fat-num">В среднем на задачу</th></tr></thead>
 <tbody>{rows.map(r=><tr key={r.name}><td>{r.name}</td><td className="fat-num" data-label="Время">{hm(r.minutes)}</td><td className="fat-num" data-label="Доля">{share(r.minutes,total)}</td>
  <td className="fat-num" data-label="Задач">{number(r.tasks)}</td><td className="fat-num" data-label="В среднем на задачу">{hm(Math.round(r.minutes/r.tasks))}</td></tr>)}</tbody></table></div></section>;}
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
  <div className="fat-kpis">
   <article className="fat-kpi"><span>Записано за {d.days} дней</span><strong>{hm(d.total)}</strong><small>≈ {hm(Math.round(d.total/d.days))} в день</small></article>
   <article className="fat-kpi"><span>Задач</span><strong>{number(d.tasks)}</strong><small>в среднем {hm(Math.round(d.total/d.tasks))} на задачу</small></article>
   <article className="fat-kpi"><span>Записей</span><strong>{number(d.entries)}</strong><small>{own?'ваших':`от ${d.people.length} сотрудников`}</small></article>
  </div>
  <section className="fat-panel"><h2>Время по дням, часов</h2><div className="fat-chart fat-chart-small"><ResponsiveContainer width="100%" height="100%"><BarChart data={d.daily.map(x=>({day:short(x.day),hours:Math.round(x.minutes/6)/10}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="#ebe8f2"/><XAxis dataKey="day" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={40}/><Tooltip/><Bar dataKey="hours" name="Часов" fill="#5b44c2" radius={[3,3,0,0]}/></BarChart></ResponsiveContainer></div></section>
  {!own&&<><h2 className="fat-section-title">По сотрудникам</h2><Rows rows={d.people.map(p=>({...p,name:p.who}))} total={d.total} first="Сотрудник"/></>}
  <h2 className="fat-section-title">По видам работы</h2><Rows rows={d.kinds.map(k=>({...k,name:k.kind}))} total={d.total} first="Вид работы"/>
  <section className="fat-panel"><h2>Дольше всего</h2><ul className="fat-list">{d.top.map(t=><li key={t.id}>{t.open?<Link className="fat-link" href={'/tasks/'+t.id}>{t.title}</Link>:t.title}<small>{hm(t.minutes)}{t.status==='done'?' · закрыта':t.status==='cancelled'?' · отменена':''}</small></li>)}</ul></section>
  <p className="fat-muted fat-footnote">По записям времени в карточках задач с {short(d.start)} по {short(d.end)}. Учтено только записанное время — задачи, где время не записали, здесь не видны.</p>
 </>;}
