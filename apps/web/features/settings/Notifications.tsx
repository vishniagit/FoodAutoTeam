'use client';
import Link from 'next/link';
import {Users,ListTodo,Clock3} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {useState} from 'react';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {EntityHeader,Tabs,Button,ErrorState,Skeleton,Select} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
type Item={role:string;role_name:string;people:number;day:string|null;text:string;
 attention:{key:string;title:string;href:string}[];tasks:{open:number;overdue:number;today:number;items:{id:string;title:string;href:string;overdue:boolean}[]}};
type Data={items:Item[];channel:string|null};
export function Notifications(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['settings-digest'],queryFn:()=>api<Data>('/v2/settings/digest')});
 const [role,setRole]=useState('');const [copied,setCopied]=useState(false);
 const tabs=routes.filter(i=>(i.href==='/settings'||i.href.startsWith('/settings/'))&&allowed(i,user.permissions)).map(i=>i.href==='/settings'?{...i,label:'Состояние'}:i);
 const header=<EntityHeader title="Уведомления" description="Утренняя сводка для каждой роли: продажи за вчера, что требует внимания, задачи"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,current=d.items.find(i=>i.role===role)??d.items[0];
 const copy=()=>{void navigator.clipboard?.writeText(current.text).then(()=>{setCopied(true);setTimeout(()=>setCopied(false),2000);});};
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 {!d.channel&&<p className="fat-notice">Канал рассылки ещё не выбран (Telegram или Битрикс24), поэтому сводки никуда не отправляются. Ниже — какой она была бы сегодня утром: собрана из тех же данных, что «Мой день». Канал выбирается в <Link className="fat-link" href="/tools/notification-settings">настройках уведомлений</Link>.</p>}
 {current&&<>{d.items.length>1&&<div style={{maxWidth:320,marginBottom:'var(--space-4)'}}><Select label="Сводка для роли" value={current.role} onChange={e=>setRole(e.target.value)}>{d.items.map(i=><option key={i.role} value={i.role}>{i.role_name}</option>)}</Select></div>}
 <MetricTiles label="Сводка уведомлений роли" items={[{label:'Сотрудников с ролью',help:{id:'settings-notifications.fea44352'} as const,value:current.people,icon:Users,featured:true},{label:'Открытых задач',help:{id:'settings-notifications.0f4f4fb7'} as const,value:current.tasks.open,icon:ListTodo,tone:'blue',note:`На сегодня — ${current.tasks.today}`},{label:'Просрочено',help:{id:'settings-notifications.e978d577'} as const,value:current.tasks.overdue,icon:Clock3,tone:current.tasks.overdue?'rose':'mint'}]} help={{id:'settings-notifications.block',context:responseHelpContext(d)}}/>
 <section className="fat-panel" data-help-anchor><h2>{current.role_name}</h2>
  <p className="fat-muted">{current.people?`Получат сотрудники с этой ролью: ${current.people}.`:'Эта роль пока никому не назначена — сводку некому получать. Назначить: «Команда → Сотрудники».'}</p>
  <div style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere',background:'var(--fat-bg)',border:'1px solid var(--fat-border)',borderRadius:'var(--fat-radius)',padding:'12px 16px',maxWidth:640,lineHeight:1.5}} aria-label="Текст сводки">{current.text}</div>
  <p><Button variant="secondary" onClick={copy}>{copied?'Скопировано':'Скопировать текст'}</Button></p>
  {(current.attention.length>0||current.tasks.items.length>0)&&<><HelpHeading as="h3" help={{id:'settings-notifications.661c1695'}}>Ссылки из сводки</HelpHeading><ul className="fat-list">
   {current.attention.map(a=><li key={a.key}><Link className="fat-link" href={a.href}>{a.title}</Link></li>)}
   {current.tasks.items.map(t=><li key={t.id}><Link className="fat-link" href={t.href}>{t.title}</Link><small>{t.overdue?'просрочена':'срок сегодня'}</small></li>)}
  </ul></>}
 </section></>}
 <p className="fat-muted fat-footnote">Сводка за вчерашний день по Москве. Продажи сравниваются со средним за такие же дни недели за 4 предыдущие недели. Каждая роль видит только то, что ей разрешено: закупщик и логист не получают продажи, а задачи у каждой роли — только из её очереди (у руководителя — все).</p>
 <p className="fat-muted">Канал рассылки, расписания и категории — в <Link className="fat-link" href="/tools/notification-settings">настройках уведомлений</Link>.</p>
 </div>;}
