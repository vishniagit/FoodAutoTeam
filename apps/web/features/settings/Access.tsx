'use client';
import Link from 'next/link';
import {AccessSetup,type AccessSetupData} from './AccessSetup';
import {useMemo,useState,type CSSProperties} from 'react';
import {Users,ShieldCheck,UserRoundCheck,LayoutGrid,Table2} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {EntityHeader,Tabs,ErrorState,Skeleton,Badge} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Data={authentication?:AccessSetupData;areas:{key:string;name:string}[];roles:{role:string;name:string;people:number;areas:Record<string,'read'|'write'|null>;approves:boolean}[]};
const MARK={write:'меняет',read:'видит'} as const;
type Role=Data['roles'][number];type Area={key:string;name:string;of:(role:Role)=>'read'|'write'|'approve'|null};
/** Section × role matrix; the last row is the right to approve. */
function accessColumns(roles:Role[]):ColumnDef<Area>[]{return [
 {id:'area',header:'Раздел',accessorKey:'name',meta:{help:{id:'settings-access.99d406ee'}}},
 ...roles.map((r):ColumnDef<Area>=>({id:'role-'+r.role,header:()=><>{r.name}<small>{r.people?`сотрудников: ${r.people}`:'никого'}</small></>,meta:{numeric:true},cell:({row:{original:a}})=>{const v=a.of(r);return <span className={'fat-access-'+(v==='approve'?'write':v??'none')}>{v==='approve'?'согласует':v?MARK[v]:'—'}</span>;}})),
];}
const areaRows=(d:Data):Area[]=>[...d.areas.map((a):Area=>({key:a.key,name:a.name,of:r=>r.areas[a.key]})),{key:'approves',name:'Согласование задач и заявок',of:r=>r.approves?'approve':null}];
export function Access(){const user=useSession(),path=usePathname();const [layout,setLayout]=useState<'tiles'|'table'>('table');
 const query=useQuery({queryKey:['settings-roles'],queryFn:()=>api<Data>('/v2/settings/roles')});
 const roles=query.data?.roles,columns=useMemo(()=>accessColumns(roles??[]),[roles]);
 const tabs=routes.filter(i=>(i.href==='/settings'||i.href.startsWith('/settings/'))&&allowed(i,user.permissions));
 const header=<EntityHeader title="Доступы" description="Что видит и что может менять каждая роль"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 {d.authentication&&<AccessSetup data={d.authentication}/>}
 <MetricTiles items={[{label:'Рабочих ролей',help:{id:'settings-access.ffed1653'} as const,value:d.roles.length,icon:Users,featured:true},{label:'Назначены сотрудникам',help:{id:'settings-access.05fbb159'} as const,value:d.roles.filter(r=>r.people>0).length,icon:UserRoundCheck,tone:'blue',note:'Роли с назначенными сотрудниками'},{label:'Могут согласовывать',help:{id:'settings-access.29ccf96f'} as const,value:d.roles.filter(r=>r.approves).length,icon:ShieldCheck,tone:'mint',note:'Согласование задач и заявок'}]} help={{id:'settings-access.block',context:responseHelpContext(d)}}/>
 <div className={styles.toolbar}><HelpHeading as="h2" help={{id:'settings-access.88840f8f'}}>Права по ролям</HelpHeading><div className={styles.view} role="group" aria-label="Вид прав доступа"><button className="fat-control" type="button" aria-pressed={layout==='tiles'} onClick={()=>setLayout('tiles')}><LayoutGrid size={16} aria-hidden="true"/>Карточки</button><button className="fat-control" type="button" aria-pressed={layout==='table'} onClick={()=>setLayout('table')}><Table2 size={16} aria-hidden="true"/>Матрица</button></div></div>
 <p className="fat-muted fat-caption">Сотрудник получает права всех своих ролей. Роли назначаются в разделе <Link className="fat-link" href="/team/people">«Команда → Сотрудники»</Link>.</p>
 {layout==='tiles'?<section className={`${styles.grid} ${styles.compactGrid}`} aria-label="Права по ролям">{d.roles.map((r,index)=><article data-ui="record-card" className={styles.card} key={r.role} data-tone={r.approves?'violet':'blue'} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}><div className={styles.cardHead}><span className={styles.icon}><ShieldCheck size={22} aria-hidden="true"/></span><Badge tone={r.people?'success':'neutral'}>{r.people?`Сотрудников: ${r.people}`:'Никому не назначена'}</Badge></div><h3>{r.name}</h3><div className={styles.facts}><ContextHelp help={{id:'access.roles'}}/>{d.areas.map(area=><div key={area.key}><span>{area.name}</span><Badge tone={r.areas[area.key]==='write'?'success':'neutral'}>{r.areas[area.key]?MARK[r.areas[area.key]!]: 'Нет доступа'}</Badge></div>)}</div><div className={styles.cardFooter}><small>{r.approves?'Согласует задачи и заявки':'Не согласует задачи и заявки'}</small></div></article>)}</section>:<section className="fat-panel fat-flush" data-help-anchor><DataTable data={areaRows(d)} columns={columns} label="Права ролей по разделам" sortable={false} stickyHeader={false} className="fat-access" frameClassName="fat-borderless" rowId={a=>a.key}/></section>}
 {user.permissions.includes('team.write')&&<p className="fat-muted">Декларации доступа и ограничения по строкам — в <Link className="fat-link" href="/tools/access-policies">декларациях доступа</Link>.</p>}
 </div>;}
