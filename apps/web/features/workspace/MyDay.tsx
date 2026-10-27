'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {AlertTriangle,Boxes,CheckCheck,ClipboardCheck,Coins,PlugZap} from 'lucide-react';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {PageHeader,ErrorState,Skeleton} from '../../ui';
import {useSession} from './AppShell';
import {TodayMetrics} from './TodayMetrics';
import {AiDraft} from '../../ui/AiDraft';
import {NearestTasks,type DayTask} from './DayTasks';
import styles from './MyDay.module.css';
import {HelpHeading,ContextHelp} from '../../ui/ContextHelp';
import {useModuleVisibility} from './ModuleVisibility';
export type Day={team_setup?:{eligible_people:number;unassigned:number;has_profile:boolean};approvals:{id:string;title:string}[];tasks:DayTask[];signals:DayTask[];decisions:DayTask[];generated_at:string;kpis:{label:string;value:string;href:string;format?:string;complete?:boolean}[];integrations:{id:string;provider:string;kind:string;status:string;last_success_at:string|null}[]};
type Attention={total:number;kinds:{key:string;count:number}[]};
type Queue={items:DayTask[];total:number};
function counted(value:number,forms:[string,string,string]){const n=Math.abs(value)%100,last=n%10;return number(value)+' '+forms[n>=11&&n<=19?2:last===1?0:last>=2&&last<=4?1:2]}
const signalNames:Record<string,string>={'v2.s1':'Проверить закупку','v2.s2':'Пополнить остатки на площадке','v2.s3':'Проверить падение продаж','v2.s5':'Проверить расходы на рекламу','v2.s6':'Ответить на отзывы','v2.s7':'Проверить отзывы','v2.s8':'Сопоставить артикулы','v2.s9':'Исправить материалы товара','v2.s13':'Проверить подключения','v2.s15':'Ответить покупателям','v2.s16':'Запланировать поставку Ozon','v2.s17':'Проверить изменение цены','v2.s18':'Проверить запас WB','v2.content':'Исправить материалы товара','v2.price':'Проверить цены','marketplace_sync':'Проверить загрузку данных','marketplace_mapping':'Сопоставить артикулы','marketplace_costs':'Подтвердить затраты и выручку','marketplace_finance':'Проверить финансовые операции','costs':'Проверить себестоимость','finance':'Проверить финансовые данные'};
function signalTitle(source:string){return signalNames[source]??(source.startsWith('lifecycle_')?'Проверить работу команды':source.startsWith('development_review_')?'Оценить результаты запуска':source.startsWith('development_')?'Проверить разработку товара':'Проверить задачи по сигналам')}
export function MyDay(){
 const {visible}=useModuleVisibility();
 const user=useSession(),can=(permission:string)=>user.permissions.includes(permission);
 const query=useQuery({queryKey:['day'],queryFn:()=>api<Day>('/v2/me/day'),refetchInterval:30000});
 const mine=useQuery({queryKey:['tasks-v2','today','mine'],queryFn:()=>api<Queue>('/v2/tasks?scope=mine&limit=5&sort=due'),enabled:can('tasks.read'),refetchInterval:30000});
 const attention=useQuery({queryKey:['products-attention','active'],queryFn:()=>api<Attention>('/v2/products/attention?status=active'),enabled:can('catalog.read')});
 if(query.isPending)return <><PageHeader title="Сегодня"/><Skeleton/></>;
 if(!query.data)return <><PageHeader title="Сегодня"/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const day=query.data,at=new Date(day.generated_at),date=at.toLocaleDateString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'long'}),hour=Number(at.toLocaleTimeString('en-GB',{timeZone:'Europe/Moscow',hour:'2-digit'}));
 const greeting=hour<5?'Доброй ночи':hour<12?'Доброе утро':hour<18?'Добрый день':'Добрый вечер';
 const errors=day.integrations.filter(source=>source.status==='error'),providers=[...new Set(errors.map(source=>source.provider==='wb'?'WB':source.provider==='ym'?'Яндекс Маркет':'Ozon'))];
 const low=day.kpis.find(item=>item.label==='Заканчиваются'),cost=attention.data?.kinds.find(item=>item.key==='cost')?.count??0;
 const decisionIds=new Set(day.decisions.map(task=>task.id));
 const grouped=Object.values(day.signals.filter(task=>!decisionIds.has(task.id)).reduce<Record<string,DayTask[]>>((groups,task)=>{(groups[task.source]??=[]).push(task);return groups},{}));
 const cards=[
  ...(errors.length&&can('integrations.read')?[{key:'data',count:errors.length,icon:PlugZap,title:'Проверить подключения '+providers.join(' и '),note:`Ошибок загрузки: ${number(errors.length)}`,action:'Подключения',href:'/settings/integrations',tone:'danger'}]:[]),
  ...(Number(low?.value)>0&&can('procurement.read')?[{key:'stock',count:Number(low!.value),icon:Boxes,title:'Проверить запас товаров',note:`Меньше 21 дня: ${number(low!.value)}`,action:'Заказать',href:'/supply',tone:'warning'}]:[]),
  ...(cost&&can('finance.read')?[{key:'cost',count:cost,icon:Coins,title:'Указать себестоимость',note:`Товаров без себестоимости: ${number(cost)}`,action:'Себестоимость',href:'/products/costs',tone:'warning'}]:[]),
  ...(day.approvals.length?[{key:'approval',count:day.approvals.length,icon:ClipboardCheck,title:'Согласовать запросы',note:`Ожидают вашего решения: ${number(day.approvals.length)}`,action:'Согласовать',href:'/tasks/approvals',tone:'warning'}]:[]),
  ...(day.decisions.length?[{key:'decision',count:day.decisions.length,icon:AlertTriangle,title:'Решить вопросы по задачам',note:`Ожидают решения: ${number(day.decisions.length)}`,action:'Задачи',href:'/tasks?scope=team&status=waiting',tone:'warning'}]:[]),
  ...grouped.filter(group=>!(['marketplace_sync','v2.s13'].includes(group[0].source)&&errors.length)&&!(group[0].source==='v2.s2'&&Number(low?.value)>0)).map(group=>({key:'signal:'+group[0].source,count:group.length,icon:AlertTriangle,title:signalTitle(group[0].source),note:`Открытых задач: ${number(group.length)}${day.tasks.length===100?'+':''}`,action:'Задачи',href:'/tasks?scope=team&source='+encodeURIComponent(group[0].source),tone:'warning'})),
 ].filter(card=>visible(card.href)).slice(0,5);
 return <div className={styles.workspace}>
  <PageHeader title={'Сегодня, '+date} subtitle={greeting+'! Вот что требует вашего внимания.'}/>
  <AiDraft taskCode="day_summary" subjectId={at.toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'})} title="Сводка дня от ИИ"/>
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <section className={styles.decisions} aria-labelledby="today-decisions" data-ui="today-decisions" data-help-anchor><div className={styles.sectionHead}><HelpHeading as="h2" help={{id:'workspace-my-day.7d5aef44'}} id="today-decisions">Нужно решить</HelpHeading>{visible('/operations')&&<Link className="fat-link" href="/operations">Все сигналы · {number(day.signals.length)}{day.tasks.length===100?'+':''}</Link>}</div>
   {cards.length?<div className={styles.cards}>{cards.map(card=><article className={styles.card} data-help-anchor data-tone={card.tone} key={card.key}><card.icon size={20} aria-hidden="true"/><div className={styles.cardText}><h3 title={card.title}>{card.title}</h3><p>{card.note}<ContextHelp help={{id:card.key==='stock'?'home.stock':card.key==='cost'?'home.cost':card.key==='data'?'home.data':'home.signal',context:{value:card.count,unit:'number',source:'Сводка на '+day.generated_at,warnings:[card.note]}}}/></p></div><span className={styles.mobileCount} aria-hidden="true">{number(card.count)}</span><Link className="fat-button fat-button-secondary" href={card.href}>{card.action}</Link></article>)}</div>:<p className={styles.calm}><CheckCheck size={20} aria-hidden="true"/>Срочных решений нет. Можно заняться запланированными задачами.</p>}
   {attention.error&&<p className={styles.note}>Не удалось проверить заполнение товаров. <button className="fat-link-button" onClick={()=>void attention.refetch()}>Повторить</button></p>}
  </section>
  <TodayMetrics day={day}/>
  {can('tasks.read')&&visible('/tasks?scope=mine')&&<NearestTasks items={mine.data?.items??[]} total={mine.data?.total} pending={mine.isPending} error={mine.error} retry={()=>void mine.refetch()} canCreate={can('tasks.write')} teamMissing={day.team_setup?.eligible_people===0} unassigned={day.team_setup?.unassigned}/>}
  <section className={styles.health} aria-label="Данные"><strong>Данные<ContextHelp help={{id:'home.data'}}/></strong><span>{counted(day.integrations.filter(source=>source.status==='ready').length,['загрузка','загрузки','загрузок'])} · {counted(errors.length,['ошибка','ошибки','ошибок'])}</span>{can('integrations.read')&&visible('/settings/integrations')&&<Link className="fat-link" href="/settings/integrations">Подробнее</Link>}</section>
 </div>;
}
