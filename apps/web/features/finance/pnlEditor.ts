'use client';
import {useRef,useState} from 'react';
import {useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useFormGuard} from '../../ui/FormGuard';
import type {PnlReport,PnlManual} from './pnl';

export const pnlDraft=(data:PnlReport)=>({settings:{...data.settings,tax_rate:data.settings.tax_rate??'',vat_rate:data.settings.vat_rate??'',tax_effective_from:data.settings.tax_effective_from??''},lines:data.rows.map(row=>({code:row.code,...row.manual,amount:row.manual.amount??''}))});
export type PnlDraft=ReturnType<typeof pnlDraft>;
export type PnlInput=PnlDraft['lines'][number];
export type PnlErrors=Record<string,{field:'amount'|'source_note';message:string}>;
export const exactInput=(value:string)=>value.replace(/\s/g,'').replace(',','.');
export function pnlErrors(draft:PnlDraft):PnlErrors{
 const errors:PnlErrors={};
 for(const row of draft.lines){
  if(row.mode==='auto')continue;
  if(!/^[+-]?\d{1,16}(?:\.\d{1,2})?$/.test(exactInput(row.amount)))errors[row.code]={field:'amount',message:'Укажите сумму с точностью до двух знаков после запятой.'};
  else if(row.source_note.trim().length<3)errors[row.code]={field:'source_note',message:'Укажите документ или основание: не менее трёх символов.'};
 }
 return errors;
}
export function pnlPayload(draft:PnlDraft,version:number,source_hash:string){return {version,source_hash,settings:{...draft.settings,tax_rate:draft.settings.tax_rate||null,vat_rate:draft.settings.vat_rate||null,tax_effective_from:draft.settings.tax_effective_from||null},lines:draft.lines.map(row=>({...row,amount:row.mode==='auto'?null:exactInput(row.amount)}))}}
export function usePnlEditor(data:PnlReport,saved:(value:PnlReport)=>void){
 const initial=()=>({base:pnlDraft(data),draft:pnlDraft(data),version:data.version,source_hash:data.source_hash});
 const [state,setState]=useState(initial),[errors,setErrors]=useState<PnlErrors>({}),[settingsError,setSettingsError]=useState('');
 const locked=useRef(false);
 const dirty=JSON.stringify(state.draft)!==JSON.stringify(state.base);
 const stale=state.version!==data.version||state.source_hash!==data.source_hash;
 if(!dirty&&stale)setState(initial());
 const save=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month,'PUT',pnlPayload(state.draft,state.version,state.source_hash)),onSuccess:value=>{const draft=pnlDraft(value);setState({base:draft,draft,version:value.version,source_hash:value.source_hash});setErrors({});setSettingsError('');saved(value)}});
 const readonly=!data.can_write||data.status==='closed';
 const errorStatus=(save.error as {status?:number}|null)?.status;
 const uncertain=!!save.error&&(!errorStatus||errorStatus===408||errorStatus>=500);
 const leave=useFormGuard(state.draft,save.isPending,!dirty,uncertain);
 const change=(draft:PnlDraft)=>{if(readonly||save.isPending)return;save.reset();setState(current=>({...current,draft}));setErrors({});setSettingsError('')};
 const line=(code:string,values:Partial<PnlManual>&{amount?:string})=>change({...state.draft,lines:state.draft.lines.map(row=>row.code===code?{...row,...values}:row)});
 const changedCodes=new Set(state.draft.lines.filter(row=>JSON.stringify(row)!==JSON.stringify(state.base.lines.find(base=>base.code===row.code))).map(row=>row.code));
 const settingsChanged=JSON.stringify(state.draft.settings)!==JSON.stringify(state.base.settings);
 const reset=()=>{if(save.isPending||!leave())return false;save.reset();setState(initial());setErrors({});setSettingsError('');return true};
 const submit=async()=>{
  if(locked.current||save.isPending||readonly||!dirty||stale||uncertain)return null;
  const invalid=pnlErrors(state.draft);setErrors(invalid);
  if(Object.keys(invalid).length)return Object.keys(invalid)[0];
  for(const key of ['tax_rate','vat_rate'] as const){const value=state.draft.settings[key];if(value&&(!/^\d{1,3}(?:[.]\d{1,4})?$/.test(value)||Number(value)>100)){setSettingsError('Ставка должна быть от 0 до 100 %, до четырёх знаков после запятой.');return 'settings'}}
  locked.current=true;try{await save.mutateAsync()}catch{/* Keep the exact draft and observed version. */}finally{locked.current=false}return null;
 };
 return {form:state.draft,dirty,stale,readonly,errors,settingsError,changedCodes,settingsChanged,save,line,change,reset,submit,
  canAcceptSources:state.version===data.version,acceptSources:()=>{if(state.version===data.version)setState(current=>({...current,source_hash:data.source_hash}))},
  reload:()=>reset(),uncertain};
}
export type PnlEditor=ReturnType<typeof usePnlEditor>;
