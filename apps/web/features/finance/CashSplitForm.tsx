'use client';
import {useEffect,useRef,useState} from 'react';
import {api} from '../../lib/api';
import {Button,DateInput,ErrorState,Select} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {opexAmount} from './opex';
import {cashKinds,cashMoney,cashRoot,type CashDictionary,type CashOperation} from './cash';
import s from './CashWorkspace.module.css';

export type CashPart={id?:string;amount:string;kind:string;category_code:string;category?:string;period:string;note?:string;vat?:string|null};
export function splitParts(operation:CashOperation){return (operation.source.split as {parts?:CashPart[]}|undefined)?.parts??[]}
type DraftPart=CashPart&{key:string};
export function CashSplitForm({operation,dictionary,onDone}:{operation:CashOperation;dictionary:CashDictionary;onDone:()=>void}){
 const existing=splitParts(operation);
 const part=(value:Partial<CashPart>={}):DraftPart=>({key:crypto.randomUUID(),amount:'',kind:'',category_code:'',period:operation.period.slice(0,7),note:'',vat:operation.vat==null?null:'0.00',...value});
 const [parts,setParts]=useState<DraftPart[]>(()=>existing.length?existing.map(p=>part({...p,period:p.period.slice(0,7)})):[part({amount:operation.amount,kind:operation.kind,category_code:operation.category_code,vat:operation.vat}),part()]);
 const [reason,setReason]=useState(''),[version,setVersion]=useState(operation.version),[busy,setBusy]=useState(false),[saved,setSaved]=useState(false),[uncertain,setUncertain]=useState(false),[error,setError]=useState<Error|null>(null),[preview,setPreview]=useState<{valid:boolean;total:string;difference:string}|null>(null);
 const attempt=useRef<{version:number;request_key:string;reason:string;parts:unknown[]}|null>(null);
 useEffect(()=>{if(saved)onDone()},[saved,onDone]);
 const update=(key:string,values:Partial<CashPart>)=>{setParts(old=>old.map(p=>p.key===key?{...p,...values}:p));setPreview(null);setError(null)};
 function payload(){return {version,request_key:crypto.randomUUID(),reason,parts:parts.map(p=>({amount:opexAmount(p.amount),kind:p.kind,category_code:p.category_code,period:p.period+'-01',note:p.note??'',vat:p.vat==null?null:opexAmount(p.vat)}))}}
 async function check(){setBusy(true);setError(null);try{setPreview(await api(cashRoot+'/operations/'+operation.id+'/split/preview','POST',payload()))}catch(e){setError(e as Error)}finally{setBusy(false)}}
 async function save(){setBusy(true);setError(null);try{const body=attempt.current??payload();attempt.current=body;await api(cashRoot+'/operations/'+operation.id+'/split','POST',body);setSaved(true);setUncertain(false)}catch(e){const error=e as Error,status=(error as {status?:number}).status;setError(error);const unknown=!status||status===408||status>=500;setUncertain(unknown);if(!unknown)attempt.current=null}finally{setBusy(false)}}
 return <GuardedForm data-sensitive="bank-operation" className={s.form} draft={{parts,reason}} busy={busy} clean={saved} error={error} uncertainResult={uncertain} onSubmit={event=>{event.preventDefault();return save()}}>
  <p>Одна банковская операция: <strong>{cashMoney(operation.amount)}</strong>. Разделение изменит начисления P&amp;L. Дата платежа, движение денег и сопоставление выписки сохранятся.</p>
  <fieldset disabled={busy||uncertain} className={s.fields}>
   {parts.map((p,index)=><fieldset key={p.key} className={s.splitPart}><legend>Часть {index+1}</legend><div className={s.grid}>
    <label>Сумма части {index+1}, ₽<input value={p.amount} inputMode="decimal" maxLength={22} required onChange={e=>update(p.key,{amount:e.target.value})}/></label>
    <Select label={'Статья части '+(index+1)} value={p.category_code} required onChange={e=>{const category=dictionary.categories.find(c=>c.code===e.target.value);update(p.key,{category_code:e.target.value,kind:category?.kind??''})}}><option value="">Выберите статью</option>{dictionary.categories.map(c=><option value={c.code} key={c.code}>{c.name}</option>)}</Select>
    <Select label={'Назначение части '+(index+1)} value={p.kind} required onChange={e=>{const category=dictionary.categories.find(c=>c.kind===e.target.value);update(p.key,{kind:e.target.value,category_code:category?.code??''})}}><option value="">Выберите назначение</option>{Object.entries(cashKinds).filter(([kind])=>kind!=='unclassified'&&(kind!=='salary'||dictionary.payroll_access)).map(([kind,label])=><option key={kind} value={kind}>{label}</option>)}</Select>
    <DateInput label={'Месяц начисления части '+(index+1)} type="month" value={p.period} required onChange={e=>update(p.key,{period:e.target.value})}/>
    {operation.vat!=null&&<label>НДС части {index+1}, ₽<input value={p.vat??''} inputMode="decimal" required onChange={e=>update(p.key,{vat:e.target.value})}/></label>}
   </div><label>Пояснение части {index+1}<input value={p.note??''} maxLength={500} onChange={e=>update(p.key,{note:e.target.value})}/></label><Button type="button" variant="ghost" disabled={parts.length<=2} onClick={()=>{setParts(old=>old.filter(v=>v.key!==p.key));setPreview(null)}}>Убрать часть {index+1}</Button></fieldset>)}
   <Button type="button" variant="secondary" disabled={parts.length>=50} onClick={()=>{setParts(old=>[...old,part()]);setPreview(null)}}>Добавить часть</Button>
   <label>Основание разделения<textarea value={reason} minLength={3} maxLength={500} required onChange={e=>{setReason(e.target.value);setPreview(null)}}/></label>
   <Button type="button" variant="secondary" onClick={()=>void check()}>Проверить разделение</Button>
  </fieldset>
  {preview&&<p role="status">Сумма частей: {cashMoney(preview.total)}. Осталось распределить: {cashMoney(preview.difference)}.</p>}
  {uncertain&&<p role="status">Результат сохранения неизвестен. Повтор использует тот же ключ и не создаст второе разделение.</p>}
  {error&&<ErrorState error={error}/>}
  {(error as {status?:number}|null)?.status===409&&<Button type="button" variant="secondary" onClick={async()=>{try{const current=await api<CashOperation>(cashRoot+'/operations/'+operation.id);if(current.amount!==operation.amount)throw Error('Исходная сумма изменилась. Закройте форму и откройте операцию заново.');setVersion(current.version);setPreview(null);setError(null)}catch(e){setError(e as Error)}}}>Обновить версию, сохранив части</Button>}
  <Button type="submit" disabled={busy||!uncertain&&!preview?.valid}>{uncertain?'Повторить сохранение':'Сохранить разделение'}</Button>
 </GuardedForm>;
}
