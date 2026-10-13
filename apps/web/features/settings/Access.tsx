'use client';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {EntityHeader,Tabs,ErrorState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {LegacyModule} from '../workspace/LegacyModule';
type Data={areas:{key:string;name:string}[];roles:{role:string;name:string;people:number;areas:Record<string,'read'|'write'|null>;approves:boolean}[]};
const MARK={write:'меняет',read:'видит'} as const;
export function Access(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['settings-roles'],queryFn:()=>api<Data>('/v2/settings/roles')});
 const tabs=routes.filter(i=>(i.href==='/settings'||i.href.startsWith('/settings/'))&&allowed(i,user.permissions));
 const header=<EntityHeader title="Доступы" description="Что видит и что может менять каждая роль"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 return <>{header}<Tabs active={path} items={tabs}/>
 <p className="fat-notice">Права закреплены за ролями: сотрудник получает права всех своих ролей. Роли сотрудникам назначаются в разделе «Команда → Сотрудники».</p>
 <section className="fat-panel fat-flush"><div className="fat-table-wrap fat-borderless" style={{borderTop:0}} tabIndex={0} role="region" aria-label="Права ролей по разделам"><table className="fat-table fat-access"><thead><tr><th>Раздел</th>{d.roles.map(r=><th key={r.role} className="fat-num">{r.name}<small>{r.people?`сотрудников: ${r.people}`:'никого'}</small></th>)}</tr></thead>
  <tbody>{d.areas.map(a=><tr key={a.key}><td>{a.name}</td>{d.roles.map(r=>{const v=r.areas[a.key];return <td key={r.role} className={'fat-num fat-access-'+(v??'none')} data-label={r.name}>{v?MARK[v]:'—'}</td>;})}</tr>)}
   <tr><td>Согласование задач и заявок</td>{d.roles.map(r=><td key={r.role} className={'fat-num fat-access-'+(r.approves?'write':'none')} data-label={r.name}>{r.approves?'согласует':'—'}</td>)}</tr></tbody></table></div></section>
 <details className="fat-panel"><summary>Расширенные настройки: декларации доступа и ограничения по строкам</summary><LegacyModule module="access"/></details>
 </>;}
