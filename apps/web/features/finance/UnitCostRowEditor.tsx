'use client';
import {useState} from 'react';
import {Button} from '../../ui';
import {CancelChanges,GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {decimal,currency} from './calculations';
import s from './CalculationCenter.module.css';

export type UnitCostFileRow={line:number;code:string;name:string;status:string;cost:string|null;source_cost:string|null;source_code?:string|null;cost_basis?:'total_cost'|'purchase_component';purchase_price?:string|null;correction_note?:string;cost_cell?:string;formula?:string|null;issues?:string[]};

export function UnitCostRowEditor({row,existing,onSave,onRemove,onClose}:{row:UnitCostFileRow;existing:boolean;onSave:(row:UnitCostFileRow,restored?:boolean)=>void;onRemove:()=>void;onClose:()=>void}){
 const [code,setCode]=useState(row.code),[cost,setCost]=useState(row.cost??''),[note,setNote]=useState(row.correction_note??(existing?'':'Ручной ввод'));
 const amount=decimal(cost),valid=/^\d+(\.\d{1,6})?$/.test(amount)&&Number(amount)>0&&Number(amount)<=1000000000;
 const validCode=/^[0-9A-Za-zА-Яа-я._-]{3,64}$/.test(code.trim());
 const original=existing&&(row.source_code!=null||row.source_cost!=null);
 const purchase=row.cost_basis==='purchase_component';
 return <GuardedDialog open onOpenChange={open=>{if(!open)onClose()}} title={existing?'Правка строки':'Добавить товар вручную'} description="Правка попадёт в предпросмотр. Затем её можно сохранить для сверки или применить с выбранной даты.">
  {original&&<p>Из источника: {row.source_code??row.code} · {row.source_cost!=null&&!Number.isFinite(Number(decimal(row.source_cost)))?row.source_cost:currency(row.source_cost==null?null:decimal(row.source_cost))}{row.cost_cell?' · '+row.cost_cell:''}</p>}
  {purchase&&<p className={s.warning}>В этой строке закупочная цена — только компонент стоимости. Сохраните её для сверки; полную себестоимость задайте отдельным расчётом с составом затрат.</p>}
  <GuardedForm draft={{code,cost,note}} busy={false} className={s.form} onSubmit={()=>{if((valid||purchase)&&validCode)onSave({...row,code:code.trim(),cost:purchase?null:amount,source_code:row.source_code??(row.source_cost!==null?row.code:null),correction_note:note.trim()})}}>
   <label>Код SKU<input required minLength={3} maxLength={64} value={code} onChange={e=>setCode(e.target.value)}/></label>
   <label>{purchase?'Закупочная цена, ₽':'Себестоимость, ₽'}<input required={!purchase} disabled={purchase} inputMode="decimal" maxLength={40} value={purchase?row.purchase_price??row.source_cost??'':cost} onChange={e=>setCost(e.target.value)}/></label>
   <label>Комментарий к правке<input maxLength={1000} value={note} onChange={e=>setNote(e.target.value)} placeholder="Например, новая цена поставщика или исправление упаковки"/></label>
   {cost&&!valid&&<p role="alert">Введите положительную сумму до шести знаков после запятой.</p>}
   <div className={s.toolbar}><Button type="submit" disabled={!purchase&&!valid||!validCode}>{purchase?'Сохранить код для сверки':'Применить правку'}</Button><CancelChanges onCancel={onClose}/></div>
   {original&&<Button type="button" variant="secondary" onClick={()=>onSave({...row,code:row.source_code??row.code,cost:purchase?null:row.source_cost==null?null:decimal(row.source_cost),correction_note:''},true)}>Вернуть из источника</Button>}
   {existing&&<Button type="button" variant="ghost" onClick={onRemove}>Убрать строку из загрузки</Button>}
  </GuardedForm>
 </GuardedDialog>;
}
