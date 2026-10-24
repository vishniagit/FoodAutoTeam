'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,ErrorState,Skeleton} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {TotalEvidence} from './PnlEvidence';
import type {PnlReport} from './pnl';
import styles from './Pnl.module.css';

export function PnlReadiness({data,saved}:{data:PnlReport;saved:(value:PnlReport)=>void}){
 const [action,setAction]=useState<'close'|'reopen'|null>(null),[reason,setReason]=useState(''),[historyOpen,setHistoryOpen]=useState(false);
 const transition=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month+'/'+action,'POST',{version:data.version,source_hash:data.source_hash,reason}),onSuccess:value=>{saved(value);setAction(null);setReason('')}});
 const history=useQuery({queryKey:['pnl-history',data.month,data.version],enabled:historyOpen,queryFn:()=>api<{items:{id:string;version:number;action:string;reason:string;created_at:string;snapshot:PnlReport|null}[]}>('/pnl/'+data.month+'/history')});
 const rowKeys=new Set(data.rows.map(row=>row.code)),lineGaps=data.blockers.filter(blocker=>rowKeys.has(blocker.key)),otherGaps=data.blockers.filter(blocker=>!rowKeys.has(blocker.key));
 return <><section className={styles.panel}><div className={styles.sectionHead}><div><h2>Готовность месяца</h2><p>{data.status==='closed'?'Срез зафиксирован. Новые загрузки не меняют его.':data.can_close?'Все проверки пройдены. Можно зафиксировать результат.':'Устраните препятствия перед закрытием.'}</p></div><Badge tone={data.status==='closed'||data.can_close?'success':'warning'}>{data.status==='closed'?'Закрыт':data.can_close?'Готов к закрытию':'Не готов к закрытию'}</Badge></div>
 {data.status!=='closed'&&<ul className={styles.checklist}>{lineGaps.length>0&&<li><span>Подтверждение сумм</span><span>{lineGaps.length} статей требуют внимания</span><Link className="fat-link" href={'/finance/pnl/manual?month='+data.month}>Заполнить статьи</Link></li>}{otherGaps.map(blocker=><li key={blocker.key}><span>{blocker.title}</span>{blocker.key!=='calendar'&&<Link className="fat-link" href={blocker.href??'/finance/pnl/manual?month='+data.month+'#pnl-settings'}>Проверить</Link>}</li>)}</ul>}
 {data.can_write&&<Button type="button" disabled={data.status!=='closed'&&!data.can_close} onClick={()=>{transition.reset();setAction(data.status==='closed'?'reopen':'close')}}>{data.status==='closed'?'Открыть корректировку':'Закрыть месяц'}</Button>}</section>
 <details className={styles.panel} open={historyOpen} onToggle={event=>setHistoryOpen(event.currentTarget.open)}><summary>История закрытия и корректировок <span className={styles.muted}>· {data.history_count}</span></summary>{historyOpen&&(history.isPending?<Skeleton/>:history.error?<ErrorState error={history.error} retry={()=>void history.refetch()}/>:!history.data?.items.length?<p>Зафиксированных срезов пока нет.</p>:history.data.items.map(row=><details key={row.id} className={styles.history}><summary>Версия {row.version} · {row.action==='close'?'Закрытие':'Корректировка'} · {row.reason}</summary><p>{new Intl.DateTimeFormat('ru-RU',{dateStyle:'short',timeStyle:'short',timeZone:'Europe/Moscow'}).format(new Date(row.created_at))}</p>{row.snapshot?row.snapshot.totals.map(total=><details key={total.key}><summary>{total.label}</summary><TotalEvidence data={row.snapshot!} total={total}/></details>):<p role="alert">Целостность среза не подтверждена.</p>}</details>))}</details>
 <GuardedDialog open={!!action} title={action==='close'?'Закрытие месяца':'Корректировка закрытого месяца'} onOpenChange={open=>{if(!open&&!transition.isPending)setAction(null)}}><GuardedForm draft={reason} busy={transition.isPending} clean={transition.isSuccess} error={transition.error} onSubmit={()=>transition.mutateAsync()} className={styles.form}><label>Основание или причина<textarea required minLength={3} maxLength={1000} value={reason} onChange={event=>{transition.reset();setReason(event.target.value)}}/></label><p>Срез сохраняется в истории. Корректировка открывает отдельную версию.</p><Button disabled={transition.isPending}>Подтвердить {action==='close'?'закрытие':'корректировку'}</Button>{transition.error&&<ErrorState error={transition.error}/>}</GuardedForm></GuardedDialog></>;
}
