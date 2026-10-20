'use client';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,money,timestamp} from '../../lib/format';
import {KpiTile,Badge,EmptyState,ErrorState,Skeleton,CollapsiblePanel,DisplayOptions,ExpandableList,useDisplayPreferences} from '../../ui';
import {useSession} from './AppShell';
import {usePageActions} from '../../ui/WorkspaceNavigationContext';
import {MorningBrief} from './Brief';
import {MainMenu} from './MainMenu';
import {DayTasks} from './DayTasks';
import dayStyles from './DayTasks.module.css';
import styles from './MyDay.module.css';
import {Wallet,Boxes,ListTodo,Star,Package} from 'lucide-react';

/** An icon for each home KPI by what it counts. */
const kpiIcon=(k:{label:string;format?:string})=>k.format==='money'?Wallet:/заканч|запас/i.test(k.label)?Boxes:/задач/i.test(k.label)?ListTodo:/отзыв|оцен/i.test(k.label)?Star:Package;
const Digests=dynamic(()=>import('../../components/TeamDigestsWorkspace').then(m=>m.TeamDigestsWorkspace));
type Task={id:string;title:string;due_at:string;status:string;source:string};
export type Day={approvals:{id:string;title:string}[];tasks:Task[];signals:Task[];decisions:Task[];generated_at:string;kpis:{label:string;value:string;href:string;format?:string;complete?:boolean}[];integrations:{id:string;provider:string;kind:string;status:string;last_success_at:string|null}[]};
const kinds:Record<string,string>={catalog:'Ассортимент',sales:'Продажи',stocks:'Остатки',finance:'Финансы',reviews:'Отзывы',prices:'Цены',questions:'Вопросы',ads:'Реклама',funnel:'Воронка продаж',promos:'Акции'};
const defaults={menu:true,brief:true,kpis:true,signals:true,health:true,digests:true};
const displayOptions=[{key:'menu',label:'Меню разделов'},{key:'brief',label:'Утренняя сводка'},{key:'kpis',label:'Показатели дня'},{key:'signals',label:'Автоматические сигналы'},{key:'health',label:'Состояние данных'},{key:'digests',label:'Утренние и недельные сводки'}];
export function MyDay(){
 const user=useSession(),pageActions=usePageActions();
 const display=useDisplayPreferences('foodautoteam:display:my-day',defaults);
 const query=useQuery({queryKey:['day'],queryFn:()=>api<Day>('/v2/me/day'),refetchInterval:30000});
 if(query.isPending)return <Skeleton/>;
 if(query.error&&!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const day=query.data!;
 const signalIds=new Set(day.signals.map(task=>task.id));
 const personalTasks=day.tasks.filter(task=>!signalIds.has(task.id));
 const tasks=<DayTasks title="Мои задачи" items={personalTasks} canCreate={user.permissions.includes('tasks.write')} storageKey="foodautoteam:panel:day-tasks"/>;
 return <div className={styles.workspace}>
  <header className={styles.header} data-ui="page-header"><div><h1>Главная</h1><p>Задачи, решения и показатели вашей команды</p></div><div className={styles.actions}><Link className="fat-button fat-button-secondary" href="/operations">Центр команды</Link><DisplayOptions options={displayOptions} values={display.values} onChange={display.setOption} onReset={display.reset}/>{pageActions}</div></header>
  {display.values.kpis&&<div className="fat-kpis">{day.kpis.map(k=><KpiTile key={k.label} label={k.label} value={k.format==='money'?money(k.value):number(k.value)} href={k.href} icon={kpiIcon(k)} tone={k.format==='money'?'amber':/заканч|нет|просроч/i.test(k.label)?'rose':'violet'} note={k.complete===false?'Данные загружены не полностью':undefined}/>)}</div>}
  <div className="fat-grid fat-day-grid">
   <div className="fat-day-column">
    {personalTasks.length>0&&tasks}
    {display.values.signals&&<DayTasks signals title="Автоматические сигналы" items={day.signals} storageKey="foodautoteam:panel:day-signals"/>}
    {personalTasks.length===0&&tasks}
   </div>
   <div className="fat-day-column">
    <CollapsiblePanel title="Требует решения" count={day.approvals.length+day.decisions.length} storageKey="foodautoteam:panel:day-decisions">
     <ExpandableList>
      {day.approvals.map(a=><li key={a.id}><Link className={dayStyles.task} href={'/tasks/approvals?id='+a.id}><span className={dayStyles.body}><strong>{a.title}</strong><Badge tone="warning">Согласование</Badge></span></Link></li>)}
      {day.decisions.map(t=><li key={t.id}><Link className={dayStyles.task} href={'/tasks/'+t.id}><span className={dayStyles.body}><strong>{t.title}</strong><Badge tone="warning">Ожидает решения</Badge></span></Link></li>)}
     </ExpandableList>
     {!day.approvals.length&&!day.decisions.length&&<div className={dayStyles.empty}><strong>Решений не требуется</strong><p>Сейчас нет запросов, ожидающих вашего решения. Историю можно посмотреть в согласованиях.</p><Link className="fat-button fat-button-secondary" href="/tasks/approvals">Открыть согласования →</Link></div>}
    </CollapsiblePanel>
    {display.values.health&&<CollapsiblePanel title="Состояние данных" className="fat-data-health" count={day.integrations.length} storageKey="foodautoteam:panel:day-health">
     {day.integrations.length?<ExpandableList className="fat-list fat-status-list" limit={6}>{day.integrations.map(i=><li key={i.id}>
      <Link className="fat-link" href="/settings/integrations"><Badge tone={i.provider}>{i.provider==='wb'?'WB':'Ozon'}</Badge> {kinds[i.kind]} <Badge tone={i.status==='ready'?'success':i.status==='error'?'error':'warning'}>{i.status==='ready'?'Обновлено':i.status==='error'?'Нужна проверка':'Ожидает загрузки'}</Badge><br/><small>{timestamp(i.last_success_at)}</small></Link>
     </li>)}</ExpandableList>:<EmptyState title="Подключите источники" description="Загрузите ассортимент, продажи и остатки, чтобы видеть цифры дня." href="/settings/integrations" label="Подключения"/>}
    </CollapsiblePanel>}
   </div>
  </div>
  {display.values.brief&&<MorningBrief/>}
  {display.values.menu&&<MainMenu day={day} refresh={()=>query.refetch()} updating={query.isFetching} refreshError={!!query.error}/>}
  {display.values.digests&&<details className="fat-panel fat-disclosure"><summary>Утренние и недельные сводки</summary><div className="fat-legacy-module"><Digests user={user}/></div></details>}
 </div>;
}
