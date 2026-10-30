'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {Badge,EntityHeader,Tabs,ErrorState,Skeleton,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {responseHelpContext} from '../../lib/contextHelp';
import styles from './TaskRules.module.css';
export type Hint='off'|'jumpy'|'stuck';
export type RuleRow={code:string;name:string;role:string;role_name:string;mode:'active'|'observe'|'disabled';priority:'high'|'normal';days:number;source:string;
 last_run_at:string|null;signals:number|null;held:number;owners:number;median_hours:number|null;hints:Hint[];open:number;overdue:number;high:number;unassigned:number;created:number;closed:number;by_rule:number;by_people:number;within_day:number;mass:number};
const PRIORITY:Record<RuleRow['priority'],number>={high:0,normal:1};
/** Rule columns; the period column names its window in days. */
function ruleColumns(days:number):ColumnDef<RuleRow>[]{return [
 {id:'rule',header:'Правило',accessorFn:r=>`${r.code} ${r.name} ${r.role_name}`,meta:{help:{id:'team-task-rules.7a34d10f'}},cell:({row:{original:r}})=><><strong>{r.code} · {r.name}</strong><br/><small className="fat-muted">{r.role_name}{r.owners?` (${number(r.owners)} ${plural(r.owners,'сотрудник','сотрудника','сотрудников')})`:' — сотрудников нет'} · {MODE[r.mode]}{r.last_run_at?` · проверено ${timestamp(r.last_run_at)}`:''}</small>{r.hints.length>0&&<><br/>{r.hints.map(h=><Badge key={h} tone={HINT[h].tone}>{HINT[h].name}</Badge>)}</>}</>},
 {id:'due',header:'Приоритет и срок',accessorFn:r=>PRIORITY[r.priority]*1000+r.days,enableGlobalFilter:false,meta:{help:{id:'team-task-rules.5ca7ec7c'}},cell:({row:{original:r}})=>dueText(r)},
 {id:'open',header:'Открыто',accessorKey:'open',enableGlobalFilter:false,meta:{numeric:true,help:{id:'team-task-rules.8ee7d78a'}},cell:({row:{original:r}})=><>{number(r.open)}{r.overdue>0&&<><br/><small className="fat-negative">просрочено {number(r.overdue)}</small></>}</>},
 {id:'created',header:`За ${days} дней`,accessorKey:'created',enableGlobalFilter:false,meta:{numeric:true,help:{id:'team-task-rules.03e1cc48'}},cell:({row:{original:r}})=><>поставлено {number(r.created)}<br/><small className="fat-muted">закрылись сами {number(r.by_rule)} · люди {number(r.by_people)}{r.mass?` · разом ${number(r.mass)}`:''}{r.held?` · ждут после закрытия людьми ${number(r.held)}`:''}</small></>},
 {id:'hours',header:'До закрытия',accessorFn:r=>r.median_hours??undefined,sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'team-task-rules.3f4b3f62'}},cell:({row:{original:r}})=>hoursText(r.median_hours)},
];}
export type TaskRules={people:number;days:number;min_closed:number;min_open:number;mass:number;off:number;total:{open:number;overdue:number;high:number;unassigned:number;created:number;closed:number;by_rule:number;by_people:number};items:RuleRow[]};
export const HINT:Record<Hint,{name:string;tone:string}>={stuck:{name:'Задачи висят',tone:'error'},jumpy:{name:'Дёргается',tone:'warning'},off:{name:'Выключено',tone:'neutral'}};
const MODE={active:'Ставит задачи',observe:'Только наблюдает',disabled:'Выключено'};
const plural=(n:number,one:string,few:string,many:string)=>{const t=n%10,h=n%100;return t===1&&h!==11?one:t>=2&&t<=4&&(h<12||h>14)?few:many;};
/** The rule's priority and deadline: «Высокий · 1 рабочий день». */
export const dueText=(r:Pick<RuleRow,'priority'|'days'>)=>`${r.priority==='high'?'Высокий':'Обычный'} · ${number(r.days)} ${plural(r.days,'рабочий день','рабочих дня','рабочих дней')}`;
/** Typical time from a task being set to it being closed. */
export const hoursText=(h:number|null)=>h===null?'—':h<1?'меньше часа':h<48?`${number(Math.round(h))} ч`:`${number(Math.round(h/2.4)/10)} дн.`;
/** What to do about a rule, in words. */
export function hintText(r:RuleRow,h:Hint,nobody=false){
 if(h==='stuck')return `${number(r.overdue)} из ${number(r.open)} открытых просрочены`+(nobody?'':r.owners?`${r.unassigned?`, без исполнителя — ${number(r.unassigned)}`:''}. Назначьте ответственного или поменяйте срок под эту работу`:`. Сотрудников с ролью «${r.role_name}» нет — задачи некому назначить`);
 if(h==='jumpy')return `${number(r.within_day)} из ${number(r.closed)} закрытых за 30 дней закрылись сами в первые сутки — задача появляется и исчезает раньше, чем её успевают взять. Порог правила, возможно, слишком чувствительный`;
 return 'Задачи не ставятся. Правило добавлено позже остальных и ждёт, пока его включат в «Автоматизации»';}
/** How each task rule works: its tasks now and over 30 days, and what to fix. */
export function TaskRulesPage(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['team-rules'],queryFn:()=>api<TaskRules>('/v2/team/rules')});
 const tabs=routes.filter(i=>(i.href==='/team'||i.href.startsWith('/team/'))&&allowed(i,user.permissions)).map(i=>i.href==='/team'?{...i,label:'Роли и задачи'}:i);
 const header=<EntityHeader title="Правила задач" description="Какие задачи ставит система, успевают ли их делать и не дёргается ли правило"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,t=d.total,fix=d.items.filter(i=>i.hints.length),settings=user.permissions.includes('automation.write'),nobody=t.open>0&&t.unassigned===t.open;
 return <>{header}<Tabs active={path} items={tabs}/>
  <KpiRow items={[
   {label:'Открыто задач от правил',help:{id:'team-task-rules.7ef16413',context:{value:t.open,unit:'number'}} as const,value:number(t.open),note:`высокий приоритет ${number(t.high)}`},
   {label:'Просрочено',help:{id:'team-task-rules.e978d577'} as const,value:t.overdue?<span className="fat-negative">{number(t.overdue)}</span>:number(t.overdue),note:`без исполнителя ${number(t.unassigned)}`},
   {label:`Закрыто за ${d.days} дней`,value:number(t.closed),note:`сами ${number(t.by_rule)} · люди ${number(t.by_people)}`},
   {label:'Выключено правил',help:{id:'team-task-rules.5428dcb6',context:{value:d.off,unit:'number'}} as const,value:number(d.off),note:`из ${number(d.items.length)}`},
  ]} help={{id:'team-task-rules.block',context:responseHelpContext(d)}}/>
  {nobody&&<p className="fat-notice">Ни у одной задачи от правил нет исполнителя — отсюда и просрочки. {d.people?'Назначьте задачи сотрудникам.':'Добавьте сотрудников с ролями — задачи будут назначаться им сами.'} <Link className="fat-link" href="/team/people">Сотрудники →</Link></p>}
  {fix.length>0&&<section className={styles.fix} data-help-anchor><HelpHeading as="h2" help={{id:'team-task-rules.34715540'}}>Что поправить · {fix.length}</HelpHeading>
   <ul className="fat-list fat-compact">{fix.map(r=><li key={r.code}><span><strong>{r.code} · {r.name}</strong>{r.hints.map(h=><span key={h} className={styles.hint} data-tone={HINT[h].tone}><i aria-hidden="true"/>{HINT[h].name}</span>)}</span><small>{r.hints.map(h=>hintText(r,h,nobody)).join('. ')}. {r.hints.includes('off')?(settings?<Link className="fat-link" href="/settings/automation">Автоматизация →</Link>:'Включает руководитель или администратор.'):<Link className="fat-link" href={'/tasks?source='+encodeURIComponent(r.source)}>Задачи правила →</Link>}</small></li>)}</ul></section>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'team-task-rules.667d8b44'}}>Правила · {d.items.length}</HelpHeading></div>
   <DataTable data={d.items} columns={ruleColumns(d.days)} label="Список правил задач" stickyColumn="rule" cards="sales" search="Код, правило или роль" rowId={r=>r.code}/></section>
  <details className={styles.about}><summary>Как считаются показатели</summary><p className="fat-muted">Задачи, которые система ставит сама по правилам. Приоритет и срок — у каждого правила свои; правило поднимает приоритет у случая хуже обычного (большое падение продаж, отзыв о безопасности, товар продаётся каждый день). «Дёргается» — половина и больше закрытых за {d.days} дней закрылись сами в первые сутки, от {d.min_closed} закрытых; разовые массовые закрытия — {d.mass} и больше задач правила за час, например при первой загрузке, — считаются отдельно («разом»). «Задачи висят» — просрочена половина и больше открытых, от {d.min_open}. «До закрытия» — обычное (медианное) время от постановки до закрытия. Новая задача правила назначается сотруднику с её ролью, привязанному ко входу, у которого меньше открытых задач; без такого сотрудника она остаётся на роли. Если задачу закрыл человек, правило не ставит её снова, пока длится случай: после «Готово» — срок правила (данным площадки нужно время обновиться), после «Отменено» — 14 дней.</p></details>
 </>;}
