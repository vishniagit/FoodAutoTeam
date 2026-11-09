'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ArrowDownLeft,ArrowUpRight,CalendarDays,ChevronDown,Wallet} from 'lucide-react';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {Button,DateInput,EmptyState,EntityHeader,ErrorState,Skeleton} from '../../ui';
import {useSession} from '../workspace/SessionBoundary';
import {financeCents,financeDate,financeDay,financeMoney,financeSum,managementRoot,safeFinanceHref,type CashCalendar} from './financeManagement';
import styles from './FinanceManagement.module.css';

const confidence={confirmed:'Подтверждено',expected:'Ожидается',unverified:'Требует сверки'};
const dateValid=(value:string)=>/^\d{4}-\d{2}-\d{2}$/.test(value)&&!Number.isNaN(Date.parse(value+'T12:00:00Z'))&&new Date(value+'T12:00:00Z').toISOString().slice(0,10)===value;
const entryLabel=(entry:{label:string;source:string},fallback:string)=>entry.label.trim()||[fallback,entry.source.trim()].filter(Boolean).join(' · ');

export function FinanceCashCalendar(){
 const user=useSession(),params=useSearchParams(),initial=params.get('since')??params.get('from')??financeDay();
 const [since,setSince]=useState(dateValid(initial)?initial:financeDay()),[draft,setDraft]=useState(since);
 const query=useQuery({queryKey:['finance-cash-calendar',sessionScope(user),since],queryFn:({signal})=>api<CashCalendar>(managementRoot+'/cash-calendar?'+new URLSearchParams({since}),'GET',undefined,{signal}),enabled:user.permissions.includes('finance.read')});
 const data=query.data,income=data?financeSum(data.weeks.map(week=>week.income)):null,outgoing=data?financeSum(data.weeks.map(week=>week.outgoing)):null;
 return <div className={styles.workspace} data-ui="finance-cash-calendar">
  <EntityHeader title="Деньги на 13 недель" description="Поступления, согласованные обязательства и остаток денег по неделям"/>
  <div className={styles.toolbar}><form onSubmit={event=>{event.preventDefault();if(dateValid(draft))setSince(draft)}}>
   <DateInput label="Начало календаря" value={draft} required onChange={event=>setDraft(event.target.value)}/><Button type="submit" variant="secondary" disabled={!dateValid(draft)||query.isFetching}>Показать 13 недель</Button>
  </form><div className={styles.actions}><Link className="fat-button fat-button-secondary" href="/finance/requests?view=execution">Исполнение расходов</Link><Link className="fat-link" href={'/finance/pnl?month='+since.slice(0,7)}>P&L месяца</Link></div></div>
  {!user.permissions.includes('finance.read')?<EmptyState title="Нет доступа к финансовому календарю" description="Для просмотра нужно право чтения финансов."/>:query.isPending?<Skeleton label="Загрузка платёжного календаря"/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:data&&<>
   <dl className={styles.metrics} aria-label="Деньги за 13 недель">
    <div><dt><Wallet size={14} aria-hidden="true"/> Начальный остаток</dt><dd>{data.opening_complete?financeMoney(data.opening_balance):'—'}<small>{data.opening_complete?'Остаток подтверждён':'Нужно подтвердить начальный остаток'}</small></dd></div>
    <div><dt><ArrowDownLeft size={14} aria-hidden="true"/> Поступления по известным датам</dt><dd>{financeMoney(income)}<small>Подтверждённые и ожидаемые источники</small></dd></div>
    <div><dt><ArrowUpRight size={14} aria-hidden="true"/> Платежи</dt><dd>{financeMoney(outgoing)}<small>Планы и обязательства без связанных дублей</small></dd></div>
   </dl>
   {(!data.complete||data.warnings.length>0)&&<section className={styles.notice} data-tone="warning" aria-label="Полнота календаря"><p><strong>Календарь требует сверки.</strong> Неподтверждённые остатки показаны отдельно от ожидаемых движений.</p>{data.warnings.length>0&&<ul>{data.warnings.map((warning,index)=><li key={warning.code+index}>{safeFinanceHref(warning.href)?<Link className="fat-link" href={safeFinanceHref(warning.href)!}>{warning.title}</Link>:warning.title}</li>)}</ul>}</section>}
   {!!data.unscheduled?.length&&<section className={styles.notice} aria-label="Поступления без подтверждённой даты"><h2>Поступления без подтверждённой даты</h2><p>Эти суммы не включены в недельный остаток. Сверьте срок перечисления или внесите подтверждённый план поступления.</p><ul>{data.unscheduled.map(entry=><li key={entry.id}>{safeFinanceHref(entry.href)?<Link className="fat-link" href={safeFinanceHref(entry.href)!}>{entryLabel(entry,'Поступление')}</Link>:entryLabel(entry,'Поступление')} · {financeMoney(entry.amount)} · {entry.source}</li>)}</ul><p><Link className="fat-link" href="/finance/expenses?tab=journal">Открыть журнал денег</Link></p></section>}
   <p className={styles.muted}>Период: {financeDate(data.since)} — {financeDate(data.until)}. Ожидаемые поступления и платежи могут меняться; подтверждение расхода в P&L не означает его оплату.</p>
   <div className={styles.workspace} aria-label="Недели календаря">{data.weeks.map((week,index)=><details className={styles.week} key={week.since} open={index===0}>
    <summary><span><strong className={styles.weekTitle}><CalendarDays size={16} aria-hidden="true"/>{financeDate(week.since)} — {financeDate(week.until)}</strong><small>{week.entries.length} событий <ChevronDown size={11} aria-hidden="true"/></small></span>
     <span><small>Поступления</small><strong>{financeMoney(week.income)}</strong></span><span><small>Платежи</small><strong>{financeMoney(week.outgoing)}</strong></span>
     <span><small>Изменение</small><strong className={financeCents(week.net)!<0n?styles.negative:undefined}>{financeMoney(week.net)}</strong></span>
     <span><small>Остаток к концу недели</small><strong className={week.balance!==null&&financeCents(week.balance)!<0n?styles.negative:undefined}>{financeMoney(week.balance)}</strong>{week.balance===null&&<small>Не подтверждён</small>}</span>
    </summary>
    <div className={styles.entries}>{week.entries.length?<ul>{week.entries.map(entry=><li key={entry.id}>
     <time dateTime={entry.day}>{financeDate(entry.day)}</time><div>{safeFinanceHref(entry.href)?<Link href={safeFinanceHref(entry.href)!}>{entryLabel(entry,entry.direction==='out'?'Платёж':'Поступление')}</Link>:entryLabel(entry,entry.direction==='out'?'Платёж':'Поступление')}<small>{entry.source} · <span className={styles.tag} data-state={entry.confidence}>{confidence[entry.confidence]}</span></small></div>
     <strong className={entry.direction==='out'?undefined:styles.positive}>{entry.direction==='out'?'−':'+'}{financeMoney(entry.amount)}</strong>
    </li>)}</ul>:<p className={styles.muted}>На эту неделю движения не запланированы.</p>}</div>
   </details>)}</div>
  </>}
 </div>;
}
