'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select} from '../../ui';
import {cashRoot} from './cash';
import s from './CashWorkspace.module.css';
type Policy={version:number;ads_source:'unresolved'|'marketplace'|'bank'|'both';can_edit:boolean};
const labels={unresolved:'Источник не выбран',marketplace:'Удержания площадок',bank:'Банковская выписка',both:'Удержания площадок и выписка — это разные расходы'};
export function CashAdvertisingPolicy({scope,open=false}:{scope:string;open?:boolean}){
 const query=useQuery({queryKey:['cash',scope,'policy'],queryFn:()=>api<Policy>(cashRoot+'/policy')});
 return <details className={s.panel} open={open||undefined}><summary>Источник рекламы в прибыли</summary><p className={s.muted}>Реклама в выписке и удержания площадок могут относиться к одним деньгам — например, если рекламный кабинет пополняется со счёта. Если в выписке только блогеры, соцсети и другая реклама вне площадок, выберите оба источника. До решения владельца расчёт остаётся предварительным.</p>{query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data?<PolicyForm key={query.data.version} policy={query.data}/>:<p>Загружаем решение…</p>}</details>;
}
function PolicyForm({policy}:{policy:Policy}){
 const client=useQueryClient(),[choice,setChoice]=useState(policy.ads_source);
 const save=useMutation({mutationFn:()=>api(cashRoot+'/policy','PUT',{version:policy.version,ads_source:choice}),onSuccess:()=>{void client.invalidateQueries({queryKey:['cash']});void client.invalidateQueries({queryKey:['finance-overview']});void client.invalidateQueries({queryKey:['expense-structure']})}});
 if(!policy.can_edit)return <p className={s.muted}>Текущее решение: {labels[policy.ads_source]}. Изменяет личный администратор.</p>;
 return <form className={s.form} onSubmit={event=>{event.preventDefault();save.mutate()}}><Select help={{id:'cash.ads-source'}} label="Источник рекламных расходов" value={choice} onChange={event=>setChoice(event.target.value as Policy['ads_source'])} disabled={save.isPending}>{Object.entries(labels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select>{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||choice===policy.ads_source||(save.error as {status?:number}|null)?.status===409}>Подтвердить источник рекламы</Button></form>;
}
