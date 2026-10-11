'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from './AppShell';
type Role={role:string;name:string;open:number;overdue:number;automatic:number;people:string[]};
export function TeamRoles(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['team-roles'],queryFn:()=>api<{roles:Role[];people:number;can_manage:boolean}>('/v2/team/roles')});
 const tabs=routes.filter(i=>(i.href==='/team'||i.href.startsWith('/team/'))&&allowed(i,user.permissions)).map(i=>i.href==='/team'?{...i,label:'Роли и задачи'}:i);
 const header=<EntityHeader title="Команда" description="Кто отвечает за задачи каждой роли" action={query.data?.can_manage?<Link className="fat-button fat-button-primary" href="/team/people">Добавить сотрудника</Link>:undefined}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;const uncovered=d.roles.filter(r=>r.open&&!r.people.length);
 return <>{header}<Tabs active={path} items={tabs}/>
 {uncovered.length>0&&<section className="fat-panel fat-todo"><h2>{d.people?'Задачи без исполнителя':'В системе пока нет сотрудников'}</h2><p className="fat-muted">Автоматические задачи создаются для ролей. Пока за ролью нет человека, задачи копятся в общей очереди и никто не получает уведомлений: {uncovered.map(r=>`${r.name.toLowerCase()} — ${r.open}`).join(', ')}.</p>{d.can_manage&&<Link className="fat-button fat-button-secondary" href="/team/people">Завести сотрудников и роли</Link>}</section>}
 <section className="fat-panel fat-flush"><div className="fat-table-wrap fat-borderless" style={{borderTop:0}}><table className="fat-table fat-sales"><thead><tr><th>Роль</th><th className="fat-num">Открытых задач</th><th className="fat-num">Просрочено</th><th className="fat-num">Из них автоматических</th><th>Сотрудники</th></tr></thead>
 <tbody>{d.roles.map(r=><tr key={r.role}><td><strong>{r.name}</strong></td><td className="fat-num" data-label="Открытых">{r.open?<Link href={'/tasks?role='+r.role}>{number(r.open)}</Link>:<span className="fat-muted">0</span>}</td><td className="fat-num" data-label="Просрочено">{r.overdue?<Badge tone="error">{r.overdue}</Badge>:<span className="fat-muted">0</span>}</td><td className="fat-num" data-label="Автоматических">{number(r.automatic)}</td><td data-label="Сотрудники">{r.people.length?r.people.join(', '):<Badge tone={r.open?'warning':'neutral'}>никого</Badge>}</td></tr>)}</tbody></table></div></section>
 </>;}
