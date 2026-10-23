'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Skeleton} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {cashRoot,cashSum} from './cash';
import s from './CashWorkspace.module.css';
type Account={code:string;name:string;version:number;opening_on:string;opening_balance:string;opening_verified:boolean};
export function CashOpeningBalance({code,scope}:{code:string;scope:string}){
 const client=useQueryClient(),[open,setOpen]=useState(false);
 const query=useQuery({queryKey:['cash',scope,'account',code],queryFn:()=>api<Account>(cashRoot+'/accounts/'+encodeURIComponent(code)),enabled:open});
 return <><Button variant="secondary" onClick={()=>setOpen(true)}>Указать входящий остаток</Button><GuardedDialog title="Подтвердить входящий остаток" open={open} onOpenChange={setOpen}>{open&&(query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<OpeningForm key={query.data.version} account={query.data} onDone={()=>{setOpen(false);void client.invalidateQueries({queryKey:['cash']})}}/>)}</GuardedDialog></>;
}
function OpeningForm({account,onDone}:{account:Account;onDone:()=>void}){
 const [date,setDate]=useState(account.opening_on),[amount,setAmount]=useState(account.opening_balance),[note,setNote]=useState(''),[validation,setValidation]=useState('');
 type Body={version:number;opening_on:string;opening_balance:string;note:string};const [attempt,setAttempt]=useState<Body|null>(null);
 const save=useMutation({mutationFn:(body:Body)=>api(cashRoot+'/accounts/'+encodeURIComponent(account.code),'PATCH',body),onSuccess:onDone,onError:error=>{if([400,422].includes((error as {status?:number}).status??0))setAttempt(null)}});
 async function submit(){let body:Body;try{const value=amount.trim().replace(',','.');if(!/^-?\d{1,16}(\.\d{1,2})?$/.test(value))throw new Error('Укажите сумму с точностью до копейки');body=attempt??{version:account.version,opening_on:date,opening_balance:cashSum([value]),note:note.trim()};setValidation('')}catch(error){setValidation((error as Error).message);return}setAttempt(body);await save.mutateAsync(body)}
 return <GuardedForm data-sensitive="bank-balance" className={s.form} draft={{date,amount,note}} busy={save.isPending} error={save.error} uncertainResult={!!attempt&&!!save.error} reviewHref="/finance/expenses" onSubmit={event=>{event.preventDefault();return submit()}}><p>{account.name}. Подтверждение начального остатка сохраняется с основанием. Расхождения строк выписки остаются на проверке.</p><fieldset className={s.fields} disabled={save.isPending||!!attempt}><HelpField help={{id:'cash.opening'}}>Дата входящего остатка<input type="date" required value={date} onChange={event=>setDate(event.target.value)}/></HelpField><HelpField help={{id:'cash.opening'}}>Входящий остаток, ₽<input inputMode="decimal" required value={amount} onChange={event=>setAmount(event.target.value)} maxLength={23}/></HelpField><HelpField help={{id:'cash.opening'}}>Основание подтверждения остатка<textarea required minLength={3} maxLength={500} rows={3} value={note} onChange={event=>setNote(event.target.value)}/></HelpField></fieldset>{validation&&<p role="alert" className={s.error}>{validation}</p>}{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||(save.error as {status?:number}|null)?.status===409}>{attempt&&save.error?'Повторить подтверждение остатка':'Подтвердить входящий остаток'}</Button></GuardedForm>;
}

import {HelpField} from '../../ui/ContextHelp';
