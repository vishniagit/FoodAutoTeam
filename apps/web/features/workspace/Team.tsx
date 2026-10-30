'use client';

import {responseHelpContext} from '../../lib/contextHelp';
import {useState} from 'react';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {UserPlus} from 'lucide-react';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {EntityHeader,Tabs,ErrorState,EmptyState,Skeleton} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
import styles from './Team.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';

type Role={role:string;name:string;open:number;overdue:number;automatic:number;people:string[]};
type Filter='all'|'overdue'|'unassigned';
const STATUS={overdue:['rose','Есть просрочки'],unassigned:['amber','Нужен исполнитель'],assigned:['mint','Роль назначена'],empty:['slate','Не назначена']} as const;
const status=(r:Role)=>r.overdue?'overdue':r.open&&!r.people.length?'unassigned':r.people.length?'assigned':'empty';
const none=<span className={styles.none}>—</span>;

export function TeamRoles(){
 const user=useSession(),path=usePathname();
 const [filter,setFilter]=useState<Filter>('all');
 const query=useQuery({queryKey:['team-roles'],queryFn:()=>api<{roles:Role[];people:number;can_manage:boolean}>('/v2/team/roles')});
 const tabs=routes.filter(i=>(i.href==='/team'||i.href.startsWith('/team/'))&&allowed(i,user.permissions)).map(i=>i.href==='/team'?{...i,label:'Роли и задачи'}:i);
 const header=<EntityHeader title="Команда" description="Люди, роли и задачи — всё в одном месте" action={query.data?.can_manage?<Link className="fat-button fat-button-primary" href="/team/people"><UserPlus size={17} aria-hidden="true"/>Добавить сотрудника</Link>:undefined}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,uncovered=d.roles.filter(r=>r.open>0&&!r.people.length);
 const open=d.roles.reduce((sum,r)=>sum+r.open,0),overdue=d.roles.reduce((sum,r)=>sum+r.overdue,0);
 const visible=d.roles.filter(r=>filter==='overdue'?r.overdue>0:filter==='unassigned'?r.open>0&&!r.people.length:true);
 const filters:{value:Filter;label:string;count:number}[]=[{value:'all',label:'Все роли',count:d.roles.length},{value:'overdue',label:'С просрочками',count:d.roles.filter(r=>r.overdue>0).length},{value:'unassigned',label:'Без исполнителя',count:uncovered.length}];
 const columns:ColumnDef<Role>[]=[
  {id:'name',header:'Роль',accessorKey:'name',cell:({row:{original:r}})=><Link className={styles.role} href={'/tasks?role='+encodeURIComponent(r.role)} aria-label={`Открыть задачи: ${r.name}`}>{r.name}</Link>},
  {id:'people',header:'Сотрудники',accessorFn:r=>r.people.join(', '),cell:({row:{original:r}})=>r.people.length?r.people.join(', '):none},
  {id:'status',header:'Состояние',accessorFn:r=>status(r),cell:({row:{original:r}})=>{const [tone,label]=STATUS[status(r)];return <span className={styles.state} data-tone={tone}><i aria-hidden="true"/>{label}</span>}},
  {id:'open',header:'Открыто',accessorKey:'open',meta:{numeric:true,help:{id:'workspace-team.0f4f4fb7'}},cell:({row:{original:r}})=>r.open?number(r.open):none},
  {id:'overdue',header:'Просрочено',accessorKey:'overdue',meta:{numeric:true,help:{id:'workspace-team.e978d577'}},cell:({row:{original:r}})=>r.overdue?<span className="fat-negative">{number(r.overdue)}</span>:none},
  {id:'automatic',header:'Автоматических',accessorKey:'automatic',meta:{numeric:true,help:{id:'workspace-team.fact-c6d16d49',context:{...responseHelpContext(d),unit:'number'}}},cell:({row:{original:r}})=>r.automatic?number(r.automatic):none},
 ];
 return <>{header}<Tabs active={path} items={tabs}/><div className={styles.workspace}>
  <dl className={styles.stats} aria-label="Сводка команды">{[{label:'сотрудников',help:{id:'workspace-team.91eaf70d'} as const,value:d.people},{label:'открытых задач',help:{id:'workspace-team.0f4f4fb7'} as const,value:open},{label:'просрочено',help:{id:'workspace-team.e978d577'} as const,value:overdue}].map(item=><div key={item.label}><dd data-bad={item.label==='просрочено'&&item.value>0||undefined}>{number(item.value)}</dd><dt>{item.label}<ContextHelp help={item.help}/></dt></div>)}</dl>
  {uncovered.length>0&&<p className="fat-notice">{d.people?'Ролей с задачами без исполнителя':'В команде пока никого нет. Ролей с задачами'}: {number(uncovered.length)} — закрепите за ними сотрудников, чтобы задачи и уведомления приходили людям.{d.can_manage&&<> <Link className="fat-link" href="/team/people">Назначить сотрудников</Link></>}</p>}
  <div className={styles.toolbar}><HelpHeading as="h2" help={{id:'workspace-team.8e265679'}} id="team-roles-title">Роли и ответственность</HelpHeading><div className={styles.filters} role="group" aria-label="Фильтр ролей">{filters.map(item=><button className="fat-control" key={item.value} type="button" aria-pressed={filter===item.value} onClick={()=>setFilter(item.value)}>{item.label}<span>{number(item.count)}</span></button>)}</div></div>
  {visible.length?<section aria-labelledby="team-roles-title"><DataTable data={visible} columns={columns} label="Роли и ответственность" rowId={r=>r.role} stickyColumn="name" cards="sales" stickyHeader={false}/></section>
  :<EmptyState title={filter==='all'?'Пока нет доступных ролей':filter==='overdue'?'Нет просроченных задач':'Нет задач без исполнителя роли'} description={filter==='all'?'Здесь появятся роли и задачи, доступные вам.':'Выберите «Все роли», чтобы посмотреть всю команду.'}/>}
 </div></>;
}
