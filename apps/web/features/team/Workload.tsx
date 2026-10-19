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
type Row={key:string;name:string;open:number;overdue:number;oldest_days:number|null;created:number;closed_by_people:number;closed_auto:number;median_hours:number|null};
type Data={days:number;roles:Row[];sources:Row[];daily:{day:string;created:number;closed:number}[];overdue:{id:string;title:string;role:string;role_name:string;days:number;due_at:string}[];
 total:{open:number;overdue:number;created:number;closed_by_people:number;closed_auto:number}};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export function hours(value:number|null){if(value===null)return '—';if(value<1)return 'меньше часа';if(value<48)return number(Math.round(value))+' ч';return number(Math.round(value/24))+' дн.';}
function Table({rows,first,link}:{rows:Row[];first:string;link?:boolean}){
 return <section className="fat-panel fat-flush"><div className="fat-table-wrap fat-borderless" style={{borderTop:0}} tabIndex={0} role="region" aria-label="Нагрузка команды"><table className="fat-table fat-sales"><thead><tr><th>{first}</th><th className="fat-num">Открыто</th><th className="fat-num">Просрочено</th><th className="fat-num">Самая старая</th><th className="fat-num">Поступило</th><th className="fat-num">Закрыли люди</th><th className="fat-num">Закрылись сами</th><th className="fat-num">Время до закрытия</th></tr></thead>
 <tbody>{rows.map(r=><tr key={r.key}><td>{link&&r.open?<Link className="fat-link" href={'/tasks?role='+r.key}>{r.name}</Link>:r.name}</td>
  <td className="fat-num" data-label="Открыто">{number(r.open)}</td><td className="fat-num" data-label="Просрочено">{r.overdue?<Badge tone="error">{r.overdue}</Badge>:<span className="fat-muted">0</span>}</td>
  <td className="fat-num" data-label="Самая старая">{r.open&&r.oldest_days!==null?(r.oldest_days?number(r.oldest_days)+' дн.':'меньше дня'):'—'}</td><td className="fat-num" data-label="Поступило">{number(r.created)}</td>
  <td className="fat-num" data-label="Закрыли люди">{number(r.closed_by_people)}</td><td className="fat-num" data-label="Закрылись сами">{number(r.closed_auto)}</td>
  <td className="fat-num" data-label="Время до закрытия">{hours(r.median_hours)}</td></tr>)}</tbody></table></div></section>;}
function Breakdown({rows,title,first,link}:{rows:Row[];title:string;first:string;link?:boolean}){
 const [view,setView]=useState<'tiles'|'table'>('tiles');
 return <><div className={styles.toolbar}><h2>{title}</h2><div className={styles.view} role="group" aria-label={'Вид данных: '+title}><button className="fat-control" type="button" aria-pressed={view==='tiles'} onClick={()=>setView('tiles')}><LayoutGrid size={16} aria-hidden="true"/>Карточки</button><button className="fat-control" type="button" aria-pressed={view==='table'} onClick={()=>setView('table')}><Table2 size={16} aria-hidden="true"/>Таблица</button></div></div>{view==='table'?<Table rows={rows} first={first} link={link}/>:<section className={`${styles.grid} ${styles.compactGrid}`} aria-label={title}>{rows.map((r,index)=><article data-ui="record-card" key={r.key} className={styles.card} data-tone={r.overdue?'rose':link?'violet':'blue'} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}><div className={styles.cardHead}><span className={styles.icon}>{link?<Users size={21} aria-hidden="true"/>:<Bot size={21} aria-hidden="true"/>}</span><Badge tone={r.overdue?'error':'neutral'}>{r.overdue?'Есть просрочки':'Без просрочек'}</Badge></div><h3>{r.name}</h3><dl className={styles.cardNumbers}><div><dt>Открыто</dt><dd>{number(r.open)}</dd></div><div><dt>Просрочено</dt><dd>{number(r.overdue)}</dd></div><div><dt>Поступило</dt><dd>{number(r.created)}</dd></div></dl><div className={styles.facts}><div><span>Самая старая задача</span><strong>{r.open&&r.oldest_days!==null?(r.oldest_days?number(r.oldest_days)+' дн.':'меньше дня'):'—'}</strong></div><div><span>Время до закрытия</span><strong>{hours(r.median_hours)}</strong></div></div><details className={styles.disclosure}><summary>Закрытие задач</summary><dl className={styles.cardNumbers}><div><dt>Закрыли люди</dt><dd>{number(r.closed_by_people)}</dd></div><div><dt>Закрылись сами</dt><dd>{number(r.closed_auto)}</dd></div></dl></details>{link&&r.open>0&&<div className={styles.cardFooter}><Link className="fat-button fat-button-secondary" href={'/tasks?role='+encodeURIComponent(r.key)}>Открыть задачи <ArrowUpRight size={16} aria-hidden="true"/></Link></div>}</article>)}</section>}</>;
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
 <MetricTiles items={[{label:'Открыто',value:number(t.open),icon:ListTodo,featured:true,note:`у ${d.roles.filter(r=>r.open).length} ролей`},{label:'Просрочено',value:number(t.overdue),icon:Clock3,tone:t.overdue?'rose':'mint',note:t.open?Math.round(t.overdue*100/t.open)+' % открытых':'—'},{label:`Поступило за ${d.days} дней`,value:number(t.created),icon:Inbox,tone:'blue',note:'≈ '+number(Math.round(t.created/d.days))+' в день'},{label:'Закрыто',value:number(t.closed_by_people+t.closed_auto),icon:CheckCheck,tone:'mint',note:`людьми — ${number(t.closed_by_people)}, сами — ${number(t.closed_auto)}`}]}/>
 <section className="fat-panel"><h2>Поступило и закрыто по дням</h2><div className="fat-chart fat-chart-small"><ResponsiveContainer width="100%" height="100%"><BarChart data={d.daily.map(x=>({...x,day:short(x.day)}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="#ebe8f2"/><XAxis dataKey="day" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={40} allowDecimals={false}/><Tooltip/><Legend/><Bar dataKey="created" name="Поступило" fill="#5b44c2" radius={[3,3,0,0]}/><Bar dataKey="closed" name="Закрыто" fill="#9adbb4" radius={[3,3,0,0]}/></BarChart></ResponsiveContainer></div></section>
 <Breakdown title="По ролям" rows={d.roles} first="Роль" link/>
 <Breakdown title="Откуда задачи" rows={d.sources} first="Источник"/>
 {d.overdue.length>0&&<section className="fat-panel"><h2>Дольше всего просрочены</h2><ul className="fat-list">{d.overdue.map(o=><li key={o.id}><Link className="fat-link" href={'/tasks/'+o.id}>{o.title}</Link><small>{o.role_name} · срок был {timestamp(o.due_at)}{o.days?` · просрочено на ${o.days} дн.`:''}</small></li>)}</ul></section>}
 <p className="fat-muted fat-footnote">По журналу переходов задач за {d.days} дней. «Закрылись сами» — задачу закрыло правило, потому что причины больше нет; «Время до закрытия» — медиана от создания до закрытия. Срок задачи считается по рабочему календарю.</p>
 </div>;}
