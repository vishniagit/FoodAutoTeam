'use client';
import {useState} from 'react';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EmptyState,ErrorState,Skeleton} from '../../ui';
import {useNotice} from '../../ui/Toast';
import {cashMoney,cashRoot} from './cash';
import s from './CashWorkspace.module.css';
type Receipt={id:string;version:number;day:string;amount:string;account:string;channel:string|null};
type Expected={id:string;version:number;day:string;amount:string;channel:string;source?:'ym'};
type Match={receipt:Receipt;expected:Expected};
type Body={operation_id:string;operation_version:number;expected_id:string;expected_version:number;request_key:string;source?:'ym'};
export function CashPayouts({scope,write,onDone}:{scope:string;write:boolean;onDone:()=>void}){
 const [attempt,setAttempt]=useState<Body|null>(null),[notice,inline]=useNotice();
 const query=useQuery({queryKey:['cash',scope,'payouts'],queryFn:()=>api<{proposals:Match[];unmatched_receipts:Receipt[];unmatched_periods:Expected[]}>(cashRoot+'/payouts')});
 const save=useMutation({mutationFn:({source,...body}:Body)=>api(cashRoot+(source==='ym'?'/payouts/yandex/confirm':'/payouts/confirm'),'POST',body),onSuccess:()=>{notice('Поступление связано с выплатой площадки.');setAttempt(null);onDone()}});
 const confirm=(m:Match)=>{const body={operation_id:m.receipt.id,operation_version:m.receipt.version,expected_id:m.expected.id,expected_version:m.expected.version,request_key:crypto.randomUUID(),...(m.expected.source?{source:m.expected.source}:{})};setAttempt(body);save.mutate(body)};
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const d=query.data;
 return <section className={s.workspace} aria-label="Сверка поступлений площадок"><p className={s.muted}>Предложение появляется при совпадении суммы до копейки и даты в пределах пяти дней. Связь сохраняется только после подтверждения.</p>{inline}{save.error&&<><ErrorState error={save.error}/>{attempt&&(save.error as {status?:number}).status!==409&&<Button onClick={()=>save.mutate(attempt)} disabled={save.isPending}>Повторить подтверждение</Button>}</>}
  {save.error&&<Button variant="secondary" onClick={()=>{setAttempt(null);save.reset();void query.refetch()}}>Обновить предложения</Button>}
  {!d.proposals.length?<EmptyState title="Предложений к сверке нет" description="Добавьте банковские поступления и реестр выплат площадок."/>:d.proposals.map(m=><article className={s.panel} data-ui="record-card" key={m.receipt.id+m.expected.id}><h2>{m.expected.channel} · {cashMoney(m.receipt.amount)}</h2><p>Банк: {m.receipt.day} · {m.receipt.account}. Период выплаты: {m.expected.day}.</p>{write&&<Button disabled={save.isPending||!!attempt} onClick={()=>confirm(m)}>Подтвердить сопоставление</Button>}</article>)}
  <details className={s.panel}><summary>Поступления без периода · {d.unmatched_receipts.length}</summary><ul className={s.months}>{d.unmatched_receipts.map(r=><li key={r.id}>{r.day} · {r.channel??'Площадка не определена'}<strong>{cashMoney(r.amount)}</strong></li>)}</ul></details><details className={s.panel}><summary>Периоды без поступления · {d.unmatched_periods.length}</summary><ul className={s.months}>{d.unmatched_periods.map(p=><li key={p.id}>{p.day} · {p.channel}<strong>{cashMoney(p.amount)}</strong></li>)}</ul></details>
 </section>;
}
