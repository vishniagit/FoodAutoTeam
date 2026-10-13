'use client';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,money,timestamp} from '../../lib/format';
import {EntityHeader,KpiTile,Badge,EmptyState,ErrorState,Skeleton} from '../../ui';
import {useSession} from './AppShell';
import {MorningBrief} from './Brief';
const Digests=dynamic(()=>import('../../components/TeamDigestsWorkspace').then(m=>m.TeamDigestsWorkspace));
type Task={id:string;title:string;due_at:string;status:string;source:string};
type Day={approvals:{id:string;title:string}[];tasks:Task[];signals:Task[];decisions:Task[];generated_at:string;kpis:{label:string;value:string;href:string;format?:string;complete?:boolean}[];integrations:{id:string;provider:string;kind:string;status:string;last_success_at:string|null}[]};
const kinds:Record<string,string>={catalog:'Ассортимент',sales:'Продажи',stocks:'Остатки',finance:'Финансы',reviews:'Отзывы',prices:'Цены',questions:'Вопросы',ads:'Реклама',funnel:'Воронка продаж',promos:'Акции'};
export function MyDay(){
 const user=useSession();
 const query=useQuery({queryKey:['day'],queryFn:()=>api<Day>('/v2/me/day')});
 if(query.isPending)return <Skeleton/>;
 if(query.error)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const day=query.data;
 const signalIds=new Set(day.signals.map(task=>task.id));
 const personalTasks=day.tasks.filter(task=>!signalIds.has(task.id));
 return <>
  <EntityHeader title="Мой день" description={user.roles.map(r=>user.role_names[r]).join(' · ')}/>
  <MorningBrief/>
  <div className="fat-kpis">{day.kpis.map(k=><KpiTile key={k.label} label={k.label} value={k.format==='money'?money(k.value):number(k.value)} href={k.href} note={k.complete===false?'Данные загружены не полностью':undefined}/>)}</div>
  <div className="fat-grid fat-day-grid">
   <div className="fat-day-column">
    <TaskList title="Мои задачи" items={personalTasks}/>
    <TaskList title="Автоматические сигналы" items={day.signals}/>
   </div>
   <div className="fat-day-column">
    <section className="fat-panel">
     <h2>Требует решения</h2>
     <ul className="fat-list">
      {day.approvals.map(a=><li key={a.id}><Link href={'/tasks/approvals?id='+a.id}>{a.title}</Link></li>)}
      {day.decisions.map(t=><li key={t.id}><Link href={'/tasks/'+t.id}>{t.title}</Link></li>)}
     </ul>
     {!day.approvals.length&&!day.decisions.length&&<p>Решений, ожидающих вас, сейчас нет.</p>}
    </section>
    <section className="fat-panel fat-data-health">
     <h2>Состояние данных</h2>
     {day.integrations.length?<ul className="fat-list fat-status-list">{day.integrations.map(i=><li key={i.id}>
      <Link href="/settings/integrations"><Badge tone={i.provider}>{i.provider==='wb'?'WB':'Ozon'}</Badge> {kinds[i.kind]} <Badge tone={i.status==='ready'?'success':i.status==='error'?'error':'warning'}>{i.status==='ready'?'Обновлено':i.status==='error'?'Нужна проверка':'Ожидает загрузки'}</Badge><br/><small>{timestamp(i.last_success_at)}</small></Link>
     </li>)}</ul>:<EmptyState title="Подключите источники" description="Загрузите ассортимент, продажи и остатки, чтобы видеть цифры дня." href="/settings/integrations" label="Подключения"/>}
    </section>
   </div>
  </div>
  <details className="fat-panel"><summary>Утренние и недельные сводки</summary><div className="fat-legacy-module"><Digests user={user}/></div></details>
 </>;
}
function TaskList({title,items}:{title:string;items:Task[]}){
 return <section className="fat-panel"><h2>{title} <Badge>{items.length}</Badge></h2>
  {items.length?<ul className="fat-list">{items.slice(0,5).map(t=><li key={t.id}>
   <Link href={'/tasks/'+t.id} className="fat-task-link" title={t.title}><span>{t.title}</span><small>Срок: {timestamp(t.due_at)}</small></Link>
  </li>)}</ul>:<p>Сейчас здесь нет задач.</p>}
  <Link href="/tasks" className="fat-more-link">Все задачи →</Link>
 </section>;
}
