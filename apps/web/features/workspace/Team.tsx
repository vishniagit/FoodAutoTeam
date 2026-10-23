'use client';

import {responseHelpContext} from '../../lib/contextHelp';
import {useState,type CSSProperties} from 'react';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ArrowUpRight,Users,ListTodo,Clock3,UserPlus,Bot,Briefcase,ChartNoAxesCombined,Truck,Palette,Wallet,Shield,Package,ShoppingBag,Crown,type LucideIcon} from 'lucide-react';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {EntityHeader,Tabs,ErrorState,EmptyState} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
import styles from './Team.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';

type Role={role:string;name:string;open:number;overdue:number;automatic:number;people:string[]};
type Filter='all'|'overdue'|'unassigned';
const icons:Record<string,LucideIcon>={head:Crown,product_manager:Package,analyst:ChartNoAxesCombined,buyer:ShoppingBag,logistician:Truck,designer:Palette,marketplace_manager:Briefcase,finance:Wallet,admin:Shield};
const tones:Record<string,string>={head:'violet',product_manager:'blue',analyst:'blue',buyer:'amber',logistician:'mint',designer:'rose',marketplace_manager:'violet',finance:'mint',admin:'slate'};
const initials=(name:string)=>name.trim().split(/\s+/).slice(0,2).map(part=>part[0]).join('').toUpperCase();

export function TeamRoles(){
 const user=useSession(),path=usePathname();
 const [filter,setFilter]=useState<Filter>('all');
 const query=useQuery({queryKey:['team-roles'],queryFn:()=>api<{roles:Role[];people:number;can_manage:boolean}>('/v2/team/roles')});
 const tabs=routes.filter(i=>(i.href==='/team'||i.href.startsWith('/team/'))&&allowed(i,user.permissions)).map(i=>i.href==='/team'?{...i,label:'Роли и задачи'}:i);
 const header=<EntityHeader title="Команда" description="Люди, роли и задачи — всё в одном месте" action={query.data?.can_manage?<Link className="fat-button fat-button-primary" href="/team/people"><UserPlus size={17} aria-hidden="true"/>Добавить сотрудника</Link>:undefined}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><div className={styles.grid} role="status" aria-label="Загрузка команды">{Array.from({length:6},(_,i)=><div key={i} className={styles.skeleton}><span/><span/><span/></div>)}</div></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,uncovered=d.roles.filter(r=>r.open>0&&!r.people.length);
 const open=d.roles.reduce((sum,r)=>sum+r.open,0),overdue=d.roles.reduce((sum,r)=>sum+r.overdue,0);
 const visible=d.roles.filter(r=>filter==='overdue'?r.overdue>0:filter==='unassigned'?r.open>0&&!r.people.length:true);
 const filters:{value:Filter;label:string;count:number}[]=[{value:'all',label:'Все роли',count:d.roles.length},{value:'overdue',label:'С просрочками',count:d.roles.filter(r=>r.overdue>0).length},{value:'unassigned',label:'Без исполнителя',count:uncovered.length}];
 return <>{header}<Tabs active={path} items={tabs}/><div className={styles.workspace}>
  <section data-ui="panel" className={styles.summary} aria-label="Сводка команды">
   <div className={styles.summaryIntro}><span className={styles.eyebrow}>ОБЗОР КОМАНДЫ</span><strong data-ui="section-title">Каждая роль на виду</strong><span>Следите за задачами и распределением ответственности</span></div>
   {[{label:'Сотрудников',help:{id:'workspace-team.91eaf70d'} as const,value:d.people,icon:Users},{label:'Открытых задач',help:{id:'workspace-team.0f4f4fb7'} as const,value:open,icon:ListTodo},{label:'Просрочено',help:{id:'workspace-team.e978d577'} as const,value:overdue,icon:Clock3}].map(item=><div className={styles.summaryMetric} key={item.label}><item.icon size={18} aria-hidden="true"/><strong data-ui="metric-value">{number(item.value)}</strong><span>{item.label}</span></div>)}
  </section>
  {uncovered.length>0&&<section className={styles.notice}><span className={styles.noticeIcon}><UserPlus size={20} aria-hidden="true"/></span><div><h2>{d.people?'Есть задачи без исполнителя':'Добавьте первых сотрудников'}</h2><p>Ролей с задачами без исполнителя: {number(uncovered.length)}. Закрепите сотрудников за ролями, чтобы они получали уведомления.</p></div>{d.can_manage&&<Link className="fat-button fat-button-secondary" href="/team/people">Назначить сотрудников <ArrowUpRight size={16} aria-hidden="true"/></Link>}</section>}
  <div className={styles.toolbar}><HelpHeading as="h2" help={{id:'workspace-team.8e265679'}} id="team-roles-title">Роли и ответственность</HelpHeading><div className={styles.filters} role="group" aria-label="Фильтр ролей">{filters.map(item=><button className="fat-control" key={item.value} type="button" aria-pressed={filter===item.value} onClick={()=>setFilter(item.value)}>{item.label}<span>{number(item.count)}</span></button>)}</div></div>
  <section className={styles.grid} aria-labelledby="team-roles-title">{visible.map((r,index)=>{
   const Icon=icons[r.role]??Briefcase,tone=tones[r.role]??'slate';
   const status=r.overdue?'overdue':r.open&&!r.people.length?'unassigned':r.people.length?'assigned':'empty';
   return <article data-ui="record-card" key={r.role} className={styles.tile} data-tone={tone} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}>
    <div className={styles.tileHead}><span className={styles.icon}><Icon size={23} strokeWidth={1.8} aria-hidden="true"/></span><span className={styles.status} data-status={status}><i aria-hidden="true"/>{status==='overdue'?'Есть просрочки':status==='unassigned'?'Нужен исполнитель':status==='assigned'?'Роль назначена':'Не назначена'}</span></div>
    <h3 className={styles.roleName}>{r.name}</h3>
    <div className={styles.people}>{r.people.length?<><div className={styles.avatars} aria-hidden="true">{r.people.slice(0,3).map((name,i)=><span key={i}>{initials(name)}</span>)}{r.people.length>3&&<span>+{r.people.length-3}</span>}</div><span className={styles.peopleNames}>{r.people.join(', ')}</span></>:<><span className={styles.emptyAvatar}><Users size={16} aria-hidden="true"/></span><span>Сотрудники пока не назначены</span></>}</div>
    <dl className={styles.taskMetrics}><div><dt>Открытых задач<ContextHelp help={{id:'workspace-team.0f4f4fb7'}}/></dt><dd>{number(r.open)}</dd></div><div data-alert={r.overdue>0}><dt>Просрочено<ContextHelp help={{id:'workspace-team.e978d577'}}/></dt><dd>{number(r.overdue)}</dd></div></dl>
    <div className={styles.automatic} data-help-anchor><Bot size={15} aria-hidden="true"/><span>Автоматических задач<ContextHelp help={{id:'workspace-team.fact-c6d16d49',context:{...responseHelpContext(d),value:r.automatic,unit:'number'}}}/></span><strong>{number(r.automatic)}</strong></div>
    <Link href={'/tasks?role='+encodeURIComponent(r.role)} className={`fat-button fat-button-secondary ${styles.tileLink}`} aria-label={`Открыть задачи: ${r.name}`}><span>Открыть задачи</span><ArrowUpRight size={18} aria-hidden="true"/></Link>
   </article>;
  })}</section>
  {!visible.length&&<EmptyState title={filter==='all'?'Пока нет доступных ролей':filter==='overdue'?'Нет просроченных задач':'Нет задач без исполнителя роли'} description={filter==='all'?'Здесь появятся роли и задачи, доступные вам.':'Выберите «Все роли», чтобы посмотреть всю команду.'}/>}
 </div></>;
}
