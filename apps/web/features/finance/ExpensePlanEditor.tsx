'use client';
import {useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Button,ErrorState,DateInput} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {DataTable} from '../../ui/DataTable';
import {expenseFields,type ExpenseField,type ExpensePlan,type UnitExpenseRow} from './expensePlans';
import s from './ExpensePlans.module.css';

type Payload={expected_id:string|null;request_key:string;effective_on:string;source_ref:string;overrides:Record<ExpenseField,string|null>};
const detailColumns:ColumnDef<UnitExpenseRow['expense_details'][number]>[]=[
 {id:'label',header:'Расход площадки',cell:({row})=>row.original.label},
 {id:'actual',header:'Текущие условия, ₽/ед.',cell:({row:{original:d}})=>d.actual_per_unit==null?'—':money(d.actual_per_unit)},
 {id:'plan',header:'Расчёт, ₽/ед.',cell:({row:{original:d}})=><>{d.per_unit==null?'—':money(d.per_unit)}{d.planned&&<small>план</small>}</>}];
export function ExpensePlanEditor({row,write,onClose}:{row:UnitExpenseRow;write:boolean;onClose:()=>void}){
 const client=useQueryClient(),[values,setValues]=useState<Record<ExpenseField,string>>(()=>Object.fromEntries(expenseFields.map(f=>[f.key,row.plan?.overrides[f.key]??''])) as Record<ExpenseField,string>);
 const [effective,setEffective]=useState(row.plan?.effective_on??new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'})),[source,setSource]=useState(row.plan?.source_ref??'');
 const [expected,setExpected]=useState(row.plan?.id??null),[attempt,setAttempt]=useState<Payload|null>(null);
 const mutation=useMutation({mutationFn:(body:Payload)=>api<ExpensePlan>('/v2/finance/unit-economics/'+encodeURIComponent(row.id!)+'/'+row.provider+'/plan','PUT',body),
  onSuccess:async data=>{setExpected(data.id);setAttempt(null);await Promise.all([client.invalidateQueries({queryKey:['unit-economics']}),client.invalidateQueries({queryKey:['expense-structure']})])}});
 const status=(mutation.error as {status?:number}|null)?.status,uncertain=!!mutation.error&&(!status||status===408||status>=500);
 function change(key:ExpenseField,value:string){setValues(v=>({...v,[key]:value}));setAttempt(null);mutation.reset()}
 const submit=async()=>{const body=attempt??{expected_id:expected,request_key:crypto.randomUUID(),effective_on:effective,source_ref:source,
  overrides:Object.fromEntries(expenseFields.map(f=>[f.key,values[f.key].trim()?values[f.key].trim().replace(',','.'):null])) as Record<ExpenseField,string|null>};setAttempt(body);await mutation.mutateAsync(body)};
 return <GuardedDialog open onOpenChange={open=>{if(!open)onClose()}} title={'Расходы и план · '+row.name} description="Фактические удержания и отдельные плановые ставки товара">
  <p>{row.code} · {row.provider==='ym'?'Яндекс Маркет':row.provider.toUpperCase()}</p>
  {!row.source_complete&&<p className={s.notice}>Полного финансового основания нет. План можно сохранить отдельно; рассчитанный результат появится после загрузки отчёта.</p>}
  <DataTable data={row.expense_details} columns={detailColumns} label="Расходы товара" sortable={false} stickyHeader={false} rowHeader="label" rowId={d=>d.key}/>
  <GuardedForm draft={{values,effective,source}} busy={mutation.isPending} clean={mutation.isSuccess} uncertainResult={uncertain} error={mutation.error} onSubmit={submit}>
   <fieldset disabled={!write||!row.id||mutation.isPending||uncertain} className={s.editor}>
    <legend>Плановые условия{row.plan?' · версия '+row.plan.revision:''}</legend>
    <p>Пустое поле сохраняет фактический расход. Введите 0 явно, если в плане этой статьи нет. Процентные ставки считаются от цены продавца, а не от выплаты площадки.</p>
    <div className={s.fields}>{expenseFields.map(field=>{const actual=row.expense_details.find(d=>d.key===field.expense),value=field.basis==='percent'?actual?.actual_share:actual?.actual_per_unit;return <label key={field.key}>{field.label}<input aria-label={field.label} inputMode="decimal" maxLength={24} disabled={field.key==='ads_pct'&&!row.ads_override_allowed&&!values[field.key]} value={values[field.key]} placeholder={value==null?'Нет фактических данных':'По факту: '+number(Number(value))} onChange={e=>change(field.key,e.target.value)}/>{field.key==='ads_pct'&&!row.ads_override_allowed&&<small>Источник рекламы согласуется в расходах.</small>}</label>})}</div>
    <DateInput label="Планируется с" required type="date" value={effective} onChange={e=>{setEffective(e.target.value);setAttempt(null);mutation.reset()}}/>
    <label>Основание плана<textarea required minLength={3} maxLength={1000} value={source} placeholder="Будущие тарифы, договорённость или сценарий" onChange={e=>{setSource(e.target.value);setAttempt(null);mutation.reset()}}/></label>
   </fieldset>
   {mutation.error&&<ErrorState error={mutation.error}/>}
   {mutation.isSuccess&&<p role="status">План сохранён. Переключитесь на «Плановые расходы», чтобы увидеть его влияние.</p>}
   {write&&row.id&&<Button type="submit" disabled={mutation.isPending||status===409}>{mutation.isPending?'Сохраняем…':uncertain?'Повторить сохранение с тем же ключом':'Сохранить план'}</Button>}
  </GuardedForm>
  <p className={s.note}>Дата описывает будущие условия. Сохранение плана не меняет финансовые операции и цены на площадке.</p>
 </GuardedDialog>;
}
