'use client';
import {useState} from 'react';
import {useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {opexAmount} from './opex';
import {cashKinds,cashRoot,prepareCashReceipt,uploadCashReceipt,type CashBody,type CashDictionary,type CashOperation} from './cash';
import s from './CashWorkspace.module.css';

export function CashOperationForm({dictionary,operation,initial,submitOperation,onDone}:{dictionary:CashDictionary;operation?:CashOperation;initial?:Partial<CashOperation>;submitOperation?:(body:CashBody)=>Promise<CashOperation>;onDone:(row:CashOperation)=>void}){
 const base=operation??initial;
 const today=new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
 const [id]=useState(()=>base?.id??crypto.randomUUID());
 const [fields,setFields]=useState(()=>{
  let last='';try{last=localStorage.getItem('foodautoteam:last-cash-account')??''}catch{}
  return {paid_on:base?.paid_on??(initial?'':today),period:(base?.period??(initial?'':today)).slice(0,7),amount:base?.amount??'',account:base?.account??(dictionary.accounts.some(a=>a.code===last)?last:dictionary.accounts[0]?.code??'manual'),direction:base?.direction??'out' as 'in'|'out',kind:base?.kind??'opex',category_code:base?.category_code??'services',counterparty:base?.counterparty??'',note:base?.note??'',vat:base?.vat??'',planned:base?.planned??false,create_rule:false};
 });
 const [receipt,setReceipt]=useState<File|null>(null),[processing,setProcessing]=useState(false),[validation,setValidation]=useState(''),[attempt,setAttempt]=useState<CashBody|null>(null),[created,setCreated]=useState<CashOperation|null>(null);
 const save=useMutation({mutationFn:async(body:CashBody)=>{
  const row=created??await (submitOperation?submitOperation(body):api<CashOperation>(cashRoot+(operation?'/operations/'+operation.id:''),operation?'PATCH':'POST',body));
  setCreated(row);
  if(receipt)await uploadCashReceipt(row,receipt);
  return row;
 },onSuccess:row=>{try{localStorage.setItem('foodautoteam:last-cash-account',row.account)}catch{}onDone(row)},onError:error=>{const status=(error as {status?:number}).status;if(status&&status>=400&&status<500&&status!==408&&status!==409&&!created)setAttempt(null)}});
 const set=(key:keyof typeof fields,value:string|boolean)=>{setFields({...fields,[key]:value});setValidation('')};
 function category(code:string){const found=dictionary.categories.find(c=>c.code===code);if(found)setFields({...fields,category_code:code,kind:found.kind,direction:['marketplace_income','other_income'].includes(found.kind)?'in':fields.direction})}
 const frozen=!!attempt&&!!save.error||!!created;
 async function submit(){
  let body:CashBody;try{setValidation('');body=attempt??{id,paid_on:fields.paid_on,period:fields.period+'-01',amount:opexAmount(fields.amount),account:fields.account,direction:fields.direction,kind:fields.kind,category_code:fields.category_code,counterparty:fields.counterparty,note:fields.note,vat:fields.vat?opexAmount(fields.vat):null,planned:fields.planned,links:operation?.links??{},...(operation?{version:operation.version,create_rule:fields.create_rule}:{})}}catch(error){setValidation((error as Error).message);return}setAttempt(body);await save.mutateAsync(body);
 }
 return <GuardedForm data-sensitive="bank-operation" className={s.form} draft={{fields,receipt:receipt?{name:receipt.name,size:receipt.size}:null}} busy={save.isPending||processing} error={save.error} uncertainResult={frozen} reviewHref="/finance/expenses" onSubmit={event=>{event.preventDefault();return submit()}}>
  <fieldset className={s.fields} disabled={frozen||save.isPending||processing}>
   <HelpField help={{id:'cash.payment'}}>Сумма, ₽<input value={fields.amount} onChange={event=>set('amount',event.target.value)} inputMode="decimal" required maxLength={22} autoFocus/></HelpField>
   <div className={s.chips} role="group" aria-label="Частые статьи">{dictionary.categories.filter(c=>['ads','services','fulfillment','delivery','tax','rent'].includes(c.code)).slice(0,6).map(c=><Button key={c.code} type="button" variant={fields.category_code===c.code?'primary':'secondary'} onClick={()=>category(c.code)}>{c.name}</Button>)}</div>
   <div className={s.grid}><Select label="Счёт" value={fields.account} onChange={event=>set('account',event.target.value)}>{dictionary.accounts.map(a=><option key={a.code} value={a.code}>{a.name}</option>)}</Select><Select label="Статья" value={fields.category_code} onChange={event=>category(event.target.value)} required><option value="">Выберите статью</option>{dictionary.categories.map(c=><option key={c.code} value={c.code}>{c.name}</option>)}</Select>
    <HelpField help={{id:'cash.payment'}}>Дата платежа<input type="date" value={fields.paid_on} onChange={event=>set('paid_on',event.target.value)} required/></HelpField><HelpField help={{id:'cash.accrual'}}>Месяц начисления<input type="month" value={fields.period} onChange={event=>set('period',event.target.value)} required/></HelpField>
    <Select help={{id:'cash.payment'}} label="Направление" value={fields.direction} onChange={event=>set('direction',event.target.value)}><option value="out">Расход</option><option value="in">Поступление</option></Select><Select help={{id:'cash.kind'}} label="Назначение" value={fields.kind} onChange={event=>{const kind=event.target.value,first=dictionary.categories.find(c=>c.kind===kind);setFields({...fields,kind,category_code:first?.code??'',direction:['marketplace_income','other_income'].includes(kind)?'in':fields.direction})}}>{Object.entries(cashKinds).filter(([key])=>key!=='salary'||dictionary.payroll_access).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select>
   </div>
   <label>Контрагент<input value={fields.counterparty} onChange={event=>set('counterparty',event.target.value)} maxLength={300}/></label><label>Комментарий<textarea value={fields.note} onChange={event=>set('note',event.target.value)} maxLength={500} rows={2}/></label>
   <details><summary>Плановый платёж и НДС</summary><div className={s.fields}><HelpField help={{id:'cash.plan'}} className={s.check}><input type="checkbox" checked={fields.planned} onChange={event=>set('planned',event.target.checked)}/>Плановая операция</HelpField><label>НДС, ₽ (необязательно)<input value={fields.vat} onChange={event=>set('vat',event.target.value)} inputMode="decimal"/></label></div></details>
   <label className={s.file}>Фото или PDF чека<input type="file" accept="image/jpeg,image/png,application/pdf" capture="environment" onChange={async event=>{const input=event.currentTarget,file=input.files?.[0];setReceipt(null);if(!file)return;setProcessing(true);setValidation('');try{setReceipt(await prepareCashReceipt(file))}catch(error){setValidation((error as Error).message);input.value=''}finally{setProcessing(false)}}}/></label><p className={s.muted}>{processing?'Подготавливаем фото…':receipt?'Чек подготовлен: '+receipt.name:'Фото будет уменьшено для загрузки. PDF — до 5 МБ.'}</p>
   {operation?.review&&<label className={s.check}><input type="checkbox" checked={fields.create_rule} onChange={event=>set('create_rule',event.target.checked)} disabled={!fields.counterparty.trim()}/>Применить и запомнить правило для этого контрагента</label>}
  </fieldset>
  <p className={s.muted}>Оплата производства, переводы и тело займа учитываются в движении денег. Статья определяет, попадёт ли операция в расходы.</p>
  {validation&&<p className={s.error} role="alert">{validation}</p>}{save.error&&<ErrorState error={save.error}/>}
  {created&&save.error&&<><p role="status">Операция уже сохранена. Не удалось завершить добавление чека.</p><Button type="button" variant="secondary" onClick={()=>onDone(created)}>Открыть сохранённую операцию без чека</Button></>}
  <Button type="submit" disabled={save.isPending||processing||(save.error as {status?:number}|null)?.status===409}>{created?'Повторить добавление чека':attempt&&save.error&&(save.error as {status?:number}).status!==409?'Повторить сохранение':'Сохранить операцию'}</Button>
 </GuardedForm>;
}

import {HelpField} from '../../ui/ContextHelp';
