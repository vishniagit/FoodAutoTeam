'use client';
import {useState} from 'react';
import {useMutation,useQuery} from '@tanstack/react-query';
import Link from 'next/link';
import {Plus,Trash2} from 'lucide-react';
import {api} from '../../lib/api';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {sessionScope} from '../../lib/sessionScope';
import {Button,DateInput,ErrorState,Select,Skeleton} from '../../ui';
import {CancelChanges,GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/SessionBoundary';
import {expenseRoot,exactMoney,financeCents,financeDate,financeDay,financeMoney,financeMonth,financeSum,type ExpenseCashOption,type ExpenseDraft,type ExpenseOptions,type ExpenseRequest} from './financeManagement';
import styles from './FinanceManagement.module.css';

export function ExpenseRequestEditor({options,request,correction,onDone}:{options:ExpenseOptions;request?:ExpenseRequest;correction?:ExpenseRequest;onDone:(value:ExpenseRequest)=>void}){
 const identity=useRequestIdentity(),[base]=useState(request),[validation,setValidation]=useState('');
 const [fields,setFields]=useState<ExpenseDraft>(()=>request?{
  title:request.title,counterparty:request.counterparty,amount:request.amount,currency:'RUB',pnl_code:request.pnl_code,
  allocations:request.allocations.map(row=>({...row})),payment_schedule:request.payment_schedule.map(row=>({...row})),
  source_note:request.source_note,documents:[...request.documents],correction_of:request.correction_of,is_payroll:request.is_payroll,
 }:{title:correction?'Корректировка: '+correction.title:'',counterparty:correction?.counterparty??'',amount:'',currency:'RUB',pnl_code:correction?.pnl_code??options.pnl_codes[0]?.code??'',
  allocations:[{month:correction?.allocations[0]?.month??financeMonth(),amount:''}],payment_schedule:correction?[]:[{id:crypto.randomUUID(),label:'Оплата',due_on:financeDay(),amount:''}],source_note:'',documents:[],correction_of:correction?.id??null,is_payroll:correction?.is_payroll??false});
 const [documents,setDocuments]=useState(fields.documents.join('\n'));
 const save=useMutation({mutationFn:(body:ExpenseDraft)=>api<ExpenseRequest>(expenseRoot+(base?'/'+encodeURIComponent(base.id):''),base?'PATCH':'POST',identity({...body,...(base?{version:base.version}:{})},'request_key')),onSuccess:onDone});
 const amount=financeCents(fields.amount),allocated=financeSum(fields.allocations.map(row=>row.amount)),scheduled=financeSum(fields.payment_schedule.map(row=>row.amount));
 const correctionMode=!!fields.correction_of;
 const changeAmount=(value:string)=>setFields(previous=>({...previous,amount:value,
  allocations:previous.allocations.length===1&&previous.allocations[0].amount===previous.amount?[{...previous.allocations[0],amount:value}]:previous.allocations,
  payment_schedule:previous.payment_schedule.length===1&&previous.payment_schedule[0].amount===previous.amount?[{...previous.payment_schedule[0],amount:value}]:previous.payment_schedule}));
 async function submit(){
  setValidation('');const normalized=exactMoney(fields.amount);
  if(!normalized||amount===null||(!correctionMode&&amount<=0n)||(correctionMode&&amount===0n)){setValidation(correctionMode?'Укажите ненулевую сумму корректировки до копеек.':'Укажите положительную сумму до копеек.');return}
  if(!fields.allocations.length||allocated!==normalized){setValidation('Сумма по месяцам должна совпадать с суммой заявки.');return}
  if(fields.allocations.some(row=>!/^(?:20\d{2}|2100)-(0[1-9]|1[0-2])$/.test(row.month)||financeCents(row.amount)===null||financeCents(row.amount)===0n||((financeCents(row.amount)!<0n)!==(amount<0n)))){setValidation('Проверьте месяцы и знак сумм распределения.');return}
  if(!correctionMode&&(!fields.payment_schedule.length||scheduled!==normalized||fields.payment_schedule.some(row=>!row.due_on||financeCents(row.amount)===null||financeCents(row.amount)!<=0n))){setValidation('Укажите даты и положительные суммы платежей; их итог должен совпадать с заявкой.');return}
  if(fields.title.trim().length<3||fields.counterparty.trim().length<1||fields.source_note.trim().length<3||!fields.pnl_code){setValidation('Заполните название, контрагента, статью и основание.');return}
  await save.mutateAsync({...fields,title:fields.title.trim(),counterparty:fields.counterparty.trim(),source_note:fields.source_note.trim(),amount:normalized,
   allocations:fields.allocations.map(row=>({...row,amount:exactMoney(row.amount)!})),payment_schedule:correctionMode?[]:fields.payment_schedule.map(row=>({...row,amount:exactMoney(row.amount)!,label:row.label.trim()||'Оплата'})),documents:documents.split('\n').map(value=>value.trim()).filter(Boolean)});
 }
 return <GuardedForm className={styles.form} draft={{fields,documents}} busy={save.isPending} error={save.error} unsafeCreate={!base} clean={save.isSuccess} reviewHref={base?'/finance/requests?request='+base.id:'/finance/requests'} onSubmit={submit}>
  {correctionMode&&<div className={styles.notice}><p>Корректировка дополняет историю исходной заявки. Отрицательная сумма уменьшает начисление, положительная — увеличивает. Оплаты остаются у исходной заявки.</p></div>}
  <label>Название расхода<input required minLength={3} maxLength={200} value={fields.title} onChange={event=>setFields({...fields,title:event.target.value})}/></label>
  <label>Контрагент<input required maxLength={300} value={fields.counterparty} disabled={correctionMode} onChange={event=>setFields({...fields,counterparty:event.target.value})}/></label>
  <div className={styles.pair}><label>{correctionMode?'Сумма корректировки, ₽':'Сумма заявки, ₽'}<input required inputMode="decimal" value={fields.amount} onChange={event=>changeAmount(event.target.value)} placeholder={correctionMode?'−1 000,00':'12 000,00'}/></label>
   <Select label="Статья P&L" value={fields.pnl_code} disabled={correctionMode} required onChange={event=>setFields({...fields,pnl_code:event.target.value})}>{!fields.pnl_code&&<option value="">Выберите статью</option>}{options.pnl_codes.map(row=><option key={row.code} value={row.code}>{row.label}</option>)}</Select>
  </div>
  {options.can_payroll&&!correctionMode&&<label className="fat-check"><input type="checkbox" checked={fields.is_payroll} onChange={event=>setFields({...fields,is_payroll:event.target.checked})}/>Расход относится к фонду оплаты труда</label>}
  <fieldset><legend>Когда расход относится к прибыли</legend><p className={styles.muted}>Месяц начисления отличается от даты оплаты. Подтверждённый расход появится в P&L по этому распределению.</p>
   {fields.allocations.map((row,index)=><div className={styles.split} key={index}><DateInput label={'Месяц начисления '+(index+1)} type="month" required value={row.month} onChange={event=>setFields({...fields,allocations:fields.allocations.map((value,i)=>i===index?{...value,month:event.target.value}:value)})}/>
    <label>Сумма за месяц {index+1}, ₽<input required inputMode="decimal" value={row.amount} onChange={event=>setFields({...fields,allocations:fields.allocations.map((value,i)=>i===index?{...value,amount:event.target.value}:value)})}/></label>
    <Button type="button" variant="ghost" aria-label={'Удалить месяц '+(index+1)} disabled={fields.allocations.length===1} onClick={()=>setFields({...fields,allocations:fields.allocations.filter((_,i)=>i!==index)})}><Trash2 size={16} aria-hidden="true"/></Button>
   </div>)}
   <p className={styles.muted}>Распределено: {financeMoney(allocated)} из {financeMoney(exactMoney(fields.amount))}.</p><Button type="button" variant="secondary" onClick={()=>setFields({...fields,allocations:[...fields.allocations,{month:financeMonth(),amount:''}]})}><Plus size={15} aria-hidden="true"/>Добавить месяц</Button>
  </fieldset>
  {!correctionMode&&<fieldset><legend>Когда планируется оплата</legend>{fields.payment_schedule.map((row,index)=><div className={styles.record} key={row.id}>
   <label>Название платежа {index+1}<input required maxLength={150} value={row.label} onChange={event=>setFields({...fields,payment_schedule:fields.payment_schedule.map(value=>value.id===row.id?{...value,label:event.target.value}:value)})}/></label>
   <div className={styles.split}><DateInput label={'Дата платежа '+(index+1)} required value={row.due_on} onChange={event=>setFields({...fields,payment_schedule:fields.payment_schedule.map(value=>value.id===row.id?{...value,due_on:event.target.value}:value)})}/>
    <label>Сумма платежа {index+1}, ₽<input required inputMode="decimal" value={row.amount} onChange={event=>setFields({...fields,payment_schedule:fields.payment_schedule.map(value=>value.id===row.id?{...value,amount:event.target.value}:value)})}/></label>
    <Button type="button" variant="ghost" aria-label={'Удалить платёж '+(index+1)} disabled={fields.payment_schedule.length===1} onClick={()=>setFields({...fields,payment_schedule:fields.payment_schedule.filter(value=>value.id!==row.id)})}><Trash2 size={16} aria-hidden="true"/></Button>
   </div>
  </div>)}<p className={styles.muted}>Запланировано: {financeMoney(scheduled)} из {financeMoney(exactMoney(fields.amount))}.</p><Button type="button" variant="secondary" onClick={()=>setFields({...fields,payment_schedule:[...fields.payment_schedule,{id:crypto.randomUUID(),label:'Доплата',due_on:financeDay(),amount:''}]})}><Plus size={15} aria-hidden="true"/>Добавить платёж</Button></fieldset>}
  <label>Документ или основание<textarea required minLength={3} maxLength={2000} value={fields.source_note} onChange={event=>setFields({...fields,source_note:event.target.value})}/></label>
  <label>Номера или ссылки на документы, по одному на строку<textarea value={documents} onChange={event=>setDocuments(event.target.value)} rows={3}/></label>
  <p className={styles.muted}>Сохранение создаёт черновик. Согласование будущей траты отражает обязательство; факт для P&L подтверждается отдельно.</p>
  {validation&&<p className="fat-error-note" role="alert">{validation}</p>}{save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={save.isPending}>Сохранить черновик</Button>
 </GuardedForm>;
}

export type ExpenseAction='submit'|'confirm'|'cancel'|'approve'|'reject'|'unallocate';
const actionNames:Record<ExpenseAction,string>={submit:'Отправить на согласование',confirm:'Подтвердить факт расхода',cancel:'Отменить заявку',approve:'Согласовать расход',reject:'Отклонить расход',unallocate:'Отменить связь с платежом'};
export function ExpenseActionForm({request,action,allocationId,onDone,onCancel}:{request:ExpenseRequest;action:ExpenseAction;allocationId?:string;onDone:()=>void;onCancel:()=>void}){
 const identity=useRequestIdentity(),[base]=useState(request),[reason,setReason]=useState('');
 const save=useMutation({mutationFn:()=>{
  if(action==='approve'||action==='reject')return api('/approvals/'+encodeURIComponent(base.approval_id!)+'/decision','POST',{version:base.approval_version,decision:action==='approve'?'approve':'reject',comment:reason,role:'head'});
  const suffix=action==='unallocate'?'/payments/'+encodeURIComponent(allocationId!)+'/unallocate':'/'+action;
  const body={version:base.version,...(action==='submit'?{}:{reason})};
  return api(expenseRoot+'/'+encodeURIComponent(base.id)+suffix,'POST',identity(body,'request_key'));
 },onSuccess:onDone});
 return <GuardedForm className={styles.form} draft={{reason}} busy={save.isPending} error={save.error} clean={save.isSuccess} reviewHref={'/finance/requests?request='+base.id} onSubmit={()=>save.mutateAsync()}>
  <h3>{actionNames[action]}</h3>
  {action==='confirm'&&<p>Подтвердите, что расход возник и документы проверены. Система создаст начисления по указанным месяцам; дата оплаты не меняет период P&L.</p>}
  {action==='submit'&&<p>Руководитель получит на согласование сумму, статью, контрагента и график текущей версии заявки.</p>}
  {action==='unallocate'&&<p>Будет отменена связь с расходом. Банковская операция останется в журнале движения денег.</p>}
  {action!=='submit'&&<label>{action==='confirm'?'Основание подтверждения факта':'Комментарий или причина'}<textarea required minLength={3} maxLength={2000} value={reason} onChange={event=>setReason(event.target.value)}/></label>}
  {save.error&&<ErrorState error={save.error}/>}
  <div className={styles.actions}><Button type="submit" disabled={save.isPending||action!=='submit'&&reason.trim().length<3}>{actionNames[action]}</Button><CancelChanges onCancel={onCancel}/></div>
 </GuardedForm>;
}

export function ExpensePaymentForm({request,onDone,onCancel}:{request:ExpenseRequest;onDone:()=>void;onCancel:()=>void}){
 const user=useSession(),[base]=useState(request),identity=useRequestIdentity(),[q,setQ]=useState(''),[search,setSearch]=useState(''),[offset,setOffset]=useState(0);
 const [source,setSource]=useState<ExpenseCashOption|null>(null),[amount,setAmount]=useState(''),[stage,setStage]=useState(''),[reason,setReason]=useState(''),[validation,setValidation]=useState('');
 const query=useQuery({queryKey:['expense-payment-options',sessionScope(user),base.id,base.version,search,offset],queryFn:()=>api<{items:ExpenseCashOption[];has_more:boolean}>(expenseRoot+'/payment-options?'+new URLSearchParams({request_id:base.payment_request_id||base.id,q:search,offset:String(offset)})),staleTime:0});
 const save=useMutation({mutationFn:(value:string)=>api(expenseRoot+'/'+encodeURIComponent(base.payment_request_id||base.id)+'/payments','POST',identity({version:base.version,cash_entry_id:source!.id,cash_version:source!.version,amount:value,...(stage?{stage_id:stage}:{}),reason},'request_key')),onSuccess:onDone});
 async function submit(){setValidation('');const value=exactMoney(amount),cents=financeCents(amount);if(!source||!value||cents===null||cents<=0n||cents>financeCents(source.available)!||cents>financeCents(base.remaining)!){setValidation('Укажите положительную сумму в пределах доступного платежа и неоплаченного остатка заявки.');return}await save.mutateAsync(value)}
 return <GuardedForm className={styles.form} draft={{source:source?.id,amount,stage,reason}} busy={save.isPending} error={save.error} clean={save.isSuccess} reviewHref={'/finance/requests?request='+base.id} onSubmit={submit}>
  <h3>Связать оплату</h3><p>Выберите фактическую операцию журнала. Долю платежа можно распределить между несколькими расходами; в P&L начисление повторно не создаётся.</p>
  <label>Поиск платежа по контрагенту<input maxLength={120} value={q} onChange={event=>setQ(event.target.value)} onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();setSearch(q.trim());setOffset(0)}}}/></label>
  <Button type="button" variant="secondary" onClick={()=>{setSearch(q.trim());setOffset(0)}}>Найти платежи</Button>
  {query.isPending?<Skeleton label="Загрузка платежей"/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<Select label="Фактический платёж" required value={source?.id??''} onChange={event=>{const value=query.data.items.find(item=>item.id===event.target.value)??null;setSource(value);setValidation('')}}><option value="">Выберите операцию журнала</option>{source&&!query.data.items.some(item=>item.id===source.id)&&<option value={source.id}>{source.counterparty} · {financeMoney(source.available)}</option>}{query.data.items.map(item=><option key={item.id} value={item.id} disabled={(financeCents(item.available)??0n)<=0n}>{financeDate(item.paid_on)} · {item.counterparty||item.category} · доступно {financeMoney(item.available)}</option>)}</Select>}
  <div className={styles.actions}><Button type="button" variant="ghost" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-25))}>Более новые платежи</Button><Button type="button" variant="ghost" disabled={!query.data?.has_more} onClick={()=>setOffset(offset+25)}>Более ранние платежи</Button></div>
  {source&&<div className={styles.notice}><p>Платёж {financeDate(source.paid_on)}: {financeMoney(source.amount)}. Доступно для связывания: {financeMoney(source.available)}.</p></div>}
  <label>Сумма для этого расхода, ₽<input required inputMode="decimal" value={amount} onChange={event=>setAmount(event.target.value)}/></label>
  <Select label="Этап графика оплаты" value={stage} onChange={event=>setStage(event.target.value)}><option value="">Без привязки к этапу</option>{base.payment_schedule.map(row=><option key={row.id} value={row.id}>{row.label} · {financeDate(row.due_on)} · {financeMoney(row.amount)}</option>)}</Select>
  <label>Основание связи<textarea required minLength={3} maxLength={2000} value={reason} onChange={event=>setReason(event.target.value)}/></label>
  <p className={styles.muted}><Link className="fat-link" href="/finance/expenses?tab=journal" target="_blank" rel="noopener noreferrer">Открыть журнал денег</Link>, если фактический платёж ещё не внесён.</p>
  {validation&&<p className="fat-error-note" role="alert">{validation}</p>}{save.error&&<ErrorState error={save.error}/>}
  <div className={styles.actions}><Button type="submit" disabled={!source||save.isPending||reason.trim().length<3}>Связать платёж</Button><CancelChanges onCancel={onCancel}/></div>
 </GuardedForm>;
}
