'use client';
import {useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {cashKinds,cashRoot,type CashDictionary} from './cash';
import s from './LinkedFinanceSources.module.css';
type Category=CashDictionary['categories'][number];
const destinations:Record<string,string[]>={opex:['company_opex','advertising','fulfillment','delivery'],salary:['company_opex'],financial_expense:['interest']};
const destinationLabels:Record<string,string>={company_opex:'Расходы компании',advertising:'Реклама',fulfillment:'Фулфилмент',delivery:'Доставка',interest:'Проценты и банковские комиссии'};
const direction=(kind:string)=>['marketplace_income','other_income'].includes(kind)?'in':['financing','transfer'].includes(kind)?'both':'out';
export function CashCategoryCatalog({dictionary,scope,onSaved}:{dictionary:CashDictionary;scope:string;onSaved:()=>void}){
 const [editor,setEditor]=useState<{category?:Category}|null>(null),[chosen,setChosen]=useState('');
 return <><details className={s.notice}><summary>Справочник статей</summary><p className={s.muted}>Создайте свою статью или переименуйте существующую. Учётное назначение сохраняет историю расчётов.</p><div className={s.actions}><Button type="button" variant="secondary" onClick={()=>setEditor({})}>Создать статью</Button></div><div className={s.fields}><Select label="Статья для переименования" value={chosen} onChange={event=>setChosen(event.target.value)}><option value="">Выберите статью</option>{dictionary.categories.filter(category=>category.active!==false).map(category=><option key={category.code} value={category.code}>{category.name}</option>)}</Select><Button type="button" variant="secondary" disabled={!chosen} onClick={()=>setEditor({category:dictionary.categories.find(category=>category.code===chosen)})}>Переименовать статью</Button></div></details>
  <GuardedDialog open={!!editor} onOpenChange={open=>{if(!open)setEditor(null)}} title={editor?.category?'Изменить название статьи':'Новая статья финансов'}>{editor&&<CategoryEditor key={editor.category?.code??'new'} category={editor.category} dictionary={dictionary} scope={scope} onSaved={()=>{setEditor(null);onSaved()}}/>}</GuardedDialog>
 </>;
}
function CategoryEditor({category,dictionary,scope,onSaved}:{category?:Category;dictionary:CashDictionary;scope:string;onSaved:()=>void}){
 const client=useQueryClient(),[base]=useState(category),[code]=useState(()=>category?.code??'custom_'+crypto.randomUUID().replaceAll('-','').slice(0,20));
 const [name,setName]=useState(category?.name??''),[kind,setKind]=useState(category?.kind??'opex'),[target,setTarget]=useState(category?.pnl_code??'company_opex');
 const allowed=destinations[kind]??[],targetLabels={...destinationLabels,...Object.fromEntries(dictionary.pnl_targets?.map(item=>[item.code,item.label])??[])};
 const save=useMutation({mutationFn:()=>api(cashRoot+'/dictionary/categories'+(base?'/'+encodeURIComponent(base.code):''),base?'PATCH':'POST',{...(base?{version:base.version??0}:{code}),name:name.trim(),kind,direction:direction(kind),pnl_code:allowed.length?target:null,active:base?.active??true}),onSuccess:()=>{void client.invalidateQueries({queryKey:['cash',scope,'dictionary']});onSaved()}});
 return <GuardedForm className={s.form} draft={{name,kind,target}} busy={save.isPending} error={save.error} clean={save.isSuccess} onSubmit={()=>save.mutateAsync()}><label>Название статьи<input required minLength={1} maxLength={60} value={name} onChange={event=>setName(event.target.value)}/></label>
  <Select label="Назначение статьи" value={kind} disabled={!!base} onChange={event=>{setKind(event.target.value);setTarget(destinations[event.target.value]?.[0]??'')}}>{Object.entries(cashKinds).filter(([key])=>key!=='unclassified'&&(key!=='salary'||dictionary.payroll_access)).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select>
  {allowed.length>0?<Select label="Статья управленческого P&L" value={target} disabled={!!base} onChange={event=>setTarget(event.target.value)}>{allowed.map(code=><option key={code} value={code}>{targetLabels[code]??code}</option>)}</Select>:<p className={s.notice}>Статья относится к движению денег. Она не создаёт выручку или расход P&L автоматически.{kind==='tax'?' Начисление налога подтверждается отдельно.':''}</p>}
  <p className={s.muted}>Направление: {direction(kind)==='both'?'поступления и платежи':direction(kind)==='in'?'поступления':'платежи'}.{base?' Учётное назначение этой статьи сохраняется; для другого назначения создайте отдельную статью.':''}</p>
  {save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={save.isPending||!name.trim()||(save.error as {status?:number}|null)?.status===409}>Сохранить статью</Button>
 </GuardedForm>;
}
