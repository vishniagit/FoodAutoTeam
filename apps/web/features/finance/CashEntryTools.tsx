'use client';
import {useState} from 'react';
import {useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select,DateInput} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {ListCount} from '../../ui/ListToolbar';
import {MobileListMore,MobileRecordCard,MobileRecordList,useMobileRows} from '../../ui/MobileList';
import {opexAmount} from './opex';
import {cashMoney,cashRoot,type CashBody,type CashDictionary} from './cash';
import s from './CashWorkspace.module.css';

export function CashRecurringForm({dictionary,onDone}:{dictionary:CashDictionary;onDone:()=>void}){
 const today=new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'}),[id]=useState(()=>crypto.randomUUID());
 const [fields,setFields]=useState({amount:'',account:dictionary.accounts[0]?.code??'manual',category_code:'rent',day_of_month:String(Number(today.slice(8))),starts_on:today,ends_on:new Date(Date.parse(today)+365*86400000).toISOString().slice(0,10),note:''}),[validation,setValidation]=useState('');
 type Body={id:string;amount:string;account:string;category_code:string;kind:string;day_of_month:number;starts_on:string;ends_on:string;note:string};
 const [attempt,setAttempt]=useState<Body|null>(null);
 const save=useMutation({mutationFn:(body:Body)=>api(cashRoot+'/recurring','POST',body),onSuccess:onDone,onError:error=>{const code=(error as {status?:number}).status;if(code&&code>=400&&code<500&&code!==408)setAttempt(null)}});
 const frozen=!!attempt&&!!save.error;
 async function submit(){let body:Body;try{body=attempt??{...fields,id,amount:opexAmount(fields.amount),kind:dictionary.categories.find(c=>c.code===fields.category_code)?.kind??'opex',day_of_month:Number(fields.day_of_month)};setValidation('')}catch(error){setValidation((error as Error).message);return}setAttempt(body);await save.mutateAsync(body)}
 return <GuardedForm data-sensitive="bank-entry" className={s.form} draft={fields} busy={save.isPending} error={save.error} uncertainResult={frozen} reviewHref="/finance/expenses" onSubmit={event=>{event.preventDefault();return submit()}}><fieldset className={s.fields} disabled={frozen||save.isPending}><label>Сумма регулярного платежа, ₽<input inputMode="decimal" required value={fields.amount} onChange={event=>setFields({...fields,amount:event.target.value})}/></label><div className={s.grid}><Select label="Счёт регулярного платежа" value={fields.account} onChange={event=>setFields({...fields,account:event.target.value})}>{dictionary.accounts.map(a=><option key={a.code} value={a.code}>{a.name}</option>)}</Select><Select label="Статья регулярного платежа" value={fields.category_code} onChange={event=>setFields({...fields,category_code:event.target.value})}>{dictionary.categories.filter(c=>['opex','salary','tax','financial_expense'].includes(c.kind)).map(c=><option key={c.code} value={c.code}>{c.name}</option>)}</Select><label>День месяца<input type="number" min={1} max={31} required value={fields.day_of_month} onChange={event=>setFields({...fields,day_of_month:event.target.value})}/></label><DateInput label="С начала" type="date" required value={fields.starts_on} onChange={event=>setFields({...fields,starts_on:event.target.value})}/><DateInput label="По дату" type="date" required min={fields.starts_on} value={fields.ends_on} onChange={event=>setFields({...fields,ends_on:event.target.value})}/></div><label>Комментарий к платежам<textarea rows={2} maxLength={500} value={fields.note} onChange={event=>setFields({...fields,note:event.target.value})}/></label></fieldset><p className={s.muted}>Создаются только плановые операции. Если в месяце нет выбранного дня, используется последний день месяца. После оплаты свяжите план с фактической операцией.</p>{validation&&<p role="alert" className={s.error}>{validation}</p>}{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{frozen?'Повторить создание плана':'Создать плановые платежи'}</Button></GuardedForm>;
}

type PasteRow={line:number;operation:Omit<CashBody,'id'|'account'|'direction'|'vat'|'planned'|'links'>|null;errors:string[];id:string};
export function CashPasteForm({dictionary,onDone}:{dictionary:CashDictionary;onDone:()=>void}){
 const [text,setText]=useState(''),[account,setAccount]=useState(dictionary.accounts[0]?.code??'manual'),[rows,setRows]=useState<PasteRow[]>([]),[saved,setSaved]=useState<string[]>([]),[attempt,setAttempt]=useState<{account:string;rows:PasteRow[]}|null>(null);
 const visible=useMobileRows(rows,text);
 const preview=useMutation({mutationFn:()=>api<{items:Omit<PasteRow,'id'>[]}>(cashRoot+'/paste/preview','POST',{text}),onSuccess:result=>{setRows(result.items.map(row=>({...row,id:crypto.randomUUID()})));setSaved([]);setAttempt(null)}});
 const save=useMutation({mutationFn:async(body:NonNullable<typeof attempt>)=>{
  for(const row of body.rows){if(!row.operation||row.errors.length||saved.includes(row.id))continue;const operation={...row.operation,id:row.id,account:body.account,direction:['marketplace_income','other_income'].includes(row.operation.kind)?'in':'out',vat:null,planned:false,links:{}};await api(cashRoot,'POST',operation);setSaved(previous=>[...new Set([...previous,row.id])])}
 },onSuccess:onDone});
 const valid=rows.filter(row=>row.operation&&!row.errors.length),busy=preview.isPending||save.isPending;
 return <GuardedForm data-sensitive="bank-entry" className={s.form} draft={{text,account}} busy={busy} error={save.error??preview.error} uncertainResult={!!attempt&&!!save.error} reviewHref="/finance/expenses" onSubmit={event=>{event.preventDefault();return preview.mutateAsync()}}>
  <fieldset className={s.fields} disabled={!!attempt||busy}><Select label="Счёт вставляемых операций" value={account} onChange={event=>setAccount(event.target.value)}>{dictionary.accounts.map(a=><option key={a.code} value={a.code}>{a.name}</option>)}</Select><label>Строки из Excel<textarea rows={7} required maxLength={100000} placeholder={'дата\tсумма\tстатья\tконтрагент\tкомментарий'} value={text} onChange={event=>{setText(event.target.value);setRows([]);preview.reset()}}/></label><p className={s.muted}>Пять колонок через табуляцию: дата, сумма, статья, контрагент, комментарий. Заголовок не нужен. До 500 строк.</p><Button type="submit" variant="secondary" disabled={busy}>Проверить вставленные строки</Button></fieldset>
  {preview.error&&<ErrorState error={preview.error}/>} {save.error&&<ErrorState error={save.error}/>}
  {rows.length>0&&<><p role="status">Готовы к сохранению: {valid.length}. Ошибок строк: {rows.length-valid.length}. Сохранено: {saved.length}.</p><ListCount shown={visible.shown} total={rows.length}/><MobileRecordList>{visible.rows.map(row=><MobileRecordCard key={row.id} title={'Строка '+row.line} identity={row.errors.length?row.errors.join('; '):saved.includes(row.id)?'Сохранена':'Проверена'} metrics={row.operation?[{label:'Дата',value:row.operation.paid_on},{label:'Сумма',value:cashMoney(row.operation.amount)},{label:'Статья',value:dictionary.categories.find(c=>c.code===row.operation?.category_code)?.name??row.operation.category_code}]:[]}>{row.operation&&<p>{row.operation.counterparty} · {row.operation.note}</p>}</MobileRecordCard>)}</MobileRecordList><MobileListMore remaining={visible.remaining} onMore={visible.more}/><Button type="button" disabled={busy||!valid.length} onClick={()=>{const body=attempt??{account,rows:valid};setAttempt(body);save.mutate(body)}}>{attempt?'Продолжить сохранение':'Сохранить проверенные строки · '+valid.length}</Button></>}
 </GuardedForm>;
}
