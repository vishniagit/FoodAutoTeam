'use client';
import {useRef,useState} from 'react';
import {useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useFormGuard} from '../../ui/FormGuard';
import type {PnlReport,PnlManual,PnlCustom,PnlArticle,PnlRow} from './pnl';
import {cents,exactInput,draftRow,draftReport} from './pnlMath';
export {cents,exactInput} from './pnlMath';

export const pnlDraft=(data:PnlReport)=>({settings:{...data.settings,tax_rate:data.settings.tax_rate??'',vat_rate:data.settings.vat_rate??'',tax_effective_from:data.settings.tax_effective_from??''},custom_articles:data.rows.filter(row=>row.custom).map(row=>({...row.custom!,amount:row.custom!.amount??''})),lines:data.rows.filter(row=>!row.custom).map(row=>({code:row.code,...row.manual,amount:row.manual.amount??'',allocation:(row.allocation??null) as Record<string,string>|null}))});
export type PnlDraft=ReturnType<typeof pnlDraft>;
export type PnlInput=PnlDraft['lines'][number];
export type PnlErrors=Record<string,{field:'amount'|'source_note';message:string}>;
export function pnlErrors(draft:PnlDraft):PnlErrors{
 const errors:PnlErrors={};
 for(const row of draft.lines){
  if(row.mode==='auto')continue;
  if(!/^[+-]?\d{1,16}(?:\.\d{1,2})?$/.test(exactInput(row.amount)))errors[row.code]={field:'amount',message:'Укажите сумму с точностью до двух знаков после запятой.'};
  else if(row.source_note.trim().length<3)errors[row.code]={field:'source_note',message:'Укажите документ или основание: не менее трёх символов.'};
  else if(row.allocation){const parts=Object.values(row.allocation).filter(value=>value.trim()).map(cents);if(parts.some(part=>part===null))errors[row.code]={field:'amount',message:'Суммы по площадкам — с точностью до копеек.'};else if((parts as bigint[]).reduce((sum,part)=>sum+part,0n)!==cents(row.amount))errors[row.code]={field:'amount',message:'Сумма по площадкам должна совпадать с ручной суммой.'}}
 }
 for(const row of draft.custom_articles){const code='custom:'+row.article_id;if(row.amount&&!/^[+-]?\d{1,16}(?:\.\d{1,2})?$/.test(exactInput(row.amount)))errors[code]={field:'amount',message:'Укажите сумму с точностью до двух знаков после запятой.'};else if(row.amount&&row.source_note.trim().length<3)errors[code]={field:'source_note',message:'Укажите документ или основание: не менее трёх символов.'}}
 return errors;
}
export function pnlPayload(draft:PnlDraft,version:number,source_hash:string){return {version,source_hash,settings:{...draft.settings,tax_rate:draft.settings.tax_rate||null,vat_rate:draft.settings.vat_rate||null,tax_effective_from:draft.settings.tax_effective_from||null},custom_articles:draft.custom_articles.map(({article_id,catalog_version,effect,amount,source_note,verified,source_proof})=>({article_id,catalog_version,effect,amount:amount?exactInput(amount):null,source_note,verified,source_proof})),lines:draft.lines.map(row=>({...row,amount:row.mode==='auto'?null:exactInput(row.amount),allocation:row.mode==='auto'||!row.allocation?null:Object.fromEntries(Object.entries(row.allocation).filter(([,value])=>value.trim()).map(([key,value])=>[key,exactInput(value)]))}))}}
export function usePnlEditor(data:PnlReport,saved:(value:PnlReport)=>void){
 const initial=()=>({base:pnlDraft(data),draft:pnlDraft(data),version:data.version,source_hash:data.source_hash});
 const [state,setState]=useState(initial),[errors,setErrors]=useState<PnlErrors>({}),[settingsError,setSettingsError]=useState('');
 const locked=useRef(false);
 const dirty=JSON.stringify(state.draft)!==JSON.stringify(state.base);
 const stale=state.version!==data.version||state.source_hash!==data.source_hash;
 if(!dirty&&stale)setState(initial());
 const save=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month,'PUT',pnlPayload(state.draft,state.version,state.source_hash)),onSuccess:value=>{const draft=pnlDraft(value);setState({base:draft,draft,version:value.version,source_hash:value.source_hash});setErrors({});setSettingsError('');saved(value)}});
 const errorStatus=(save.error as {status?:number}|null)?.status;
 const uncertain=!!save.error&&(!errorStatus||errorStatus===408||errorStatus>=500);
 const readonly=!data.can_write||data.status==='closed'||uncertain;
 const leave=useFormGuard(state.draft,save.isPending,!dirty,uncertain);
 const change=(draft:PnlDraft)=>{if(readonly||save.isPending||uncertain)return;save.reset();setState(current=>({...current,draft}));setErrors({});setSettingsError('')};
 const custom=(id:string,values:Partial<PnlCustom>)=>change({...state.draft,custom_articles:state.draft.custom_articles.map(row=>{
  if(row.article_id!==id)return row;
  const parent=data.rows.find(parent=>parent.code===row.parent_code);
  const parentChanged=JSON.stringify(state.draft.lines.find(line=>line.code===row.parent_code))!==JSON.stringify(state.base.lines.find(line=>line.code===row.parent_code));
  return {...row,...values,amount:values.amount??row.amount,verified:values.verified===true&&!parentChanged,source_proof:values.verified===true&&!parentChanged?parent?.source_proof??null:row.source_proof};
 })});
 const line=(code:string,values:Partial<PnlManual>&{amount?:string;allocation?:Record<string,string>|null})=>code.startsWith('custom:')?custom(code.slice(7),values):change({...state.draft,lines:state.draft.lines.map(row=>row.code===code?{...row,...values,...(values.verified===true?{source_proof:data.rows.find(item=>item.code===code)?.auto.basis_hash??null}:{})}:row)});
 const attach=(article:PnlArticle,effect:PnlCustom['effect'])=>{
  if(state.draft.custom_articles.some(row=>row.article_id===article.id))return;
  const parent=data.rows.find(row=>row.code===article.parent_code);if(!parent)return;
  change({...state.draft,custom_articles:[...state.draft.custom_articles,{article_id:article.id,catalog_version:article.version,name:article.name,parent_code:parent.code,group:parent.group,sign:parent.sign,effect,amount:'',source_note:'',verified:false,source_proof:null}]});
 };
 // Several prepared inputs at once (import, previous month); nothing is saved until "Сохранить".
 const bulk=(lines:{code:string;values:Partial<PnlInput>}[],articles:{article:PnlArticle;values:Partial<PnlCustom>}[]=[])=>{
  const updates=new Map(lines.map(item=>[item.code,item.values]));
  const custom=state.draft.custom_articles.map(row=>({...row}));
  for(const {article,values} of articles){
   const index=custom.findIndex(row=>row.article_id===article.id);const parent=data.rows.find(row=>row.code===article.parent_code);if(!parent)continue;
   const base=index>=0?custom[index]:{article_id:article.id,catalog_version:article.version,name:article.name,parent_code:parent.code,group:parent.group,sign:parent.sign,effect:'additional' as const,amount:'',source_note:'',verified:false,source_proof:null};
   const next={...base,...values,amount:values.amount??base.amount,verified:false};if(index>=0)custom[index]=next;else custom.push(next);
  }
  for(const row of custom){const values=updates.get('custom:'+row.article_id);if(values)Object.assign(row,{...values,verified:false})}
  change({...state.draft,custom_articles:custom,lines:state.draft.lines.map(row=>updates.has(row.code)?{...row,...updates.get(row.code),verified:false}:row)});
 };
 const remove=(id:string)=>change({...state.draft,custom_articles:state.draft.custom_articles.filter(row=>row.article_id!==id)});
 const rows:PnlRow[]=data.rows.filter(row=>!row.custom).flatMap(parent=>[{...parent,manual:state.draft.lines.find(line=>line.code===parent.code)??parent.manual},...state.draft.custom_articles.filter(row=>row.parent_code===parent.code).map(custom=>{
  const saved=data.rows.find(row=>row.custom?.article_id===custom.article_id);
  return {...(saved??{code:'custom:'+custom.article_id,label:custom.name,group:custom.group,sign:custom.sign,auto:{amount:null,complete:false,source:'Ручная статья месяца',href:'/finance/pnl/manual'},manual:{mode:'replace' as const,amount:null,source_note:'',verified:false},amount:null,complete:false}),parent_code:parent.code,contributing:custom.effect==='additional',custom};
 })]);
 const changedCodes=new Set(state.draft.lines.filter(row=>JSON.stringify(row)!==JSON.stringify(state.base.lines.find(base=>base.code===row.code))).map(row=>row.code));
 for(const row of state.draft.custom_articles)if(JSON.stringify(row)!==JSON.stringify(state.base.custom_articles.find(base=>base.article_id===row.article_id)))changedCodes.add('custom:'+row.article_id);
 for(const row of state.base.custom_articles)if(!state.draft.custom_articles.some(current=>current.article_id===row.article_id))changedCodes.add('custom:'+row.article_id);
 const compositionChanged=JSON.stringify(state.draft.custom_articles)!==JSON.stringify(state.base.custom_articles);
 const settingsChanged=JSON.stringify(state.draft.settings)!==JSON.stringify(state.base.settings);
 const previewRows=data.status==='closed'?data.rows:rows.map(row=>{const preview=changedCodes.has(row.code)||row.custom?draftRow(row):row;return row.custom&&!!row.parent_code&&changedCodes.has(row.parent_code)?{...preview,complete:false,manual_stale:true,status:'partial' as const}:preview});
 const preview=draftReport(data,previewRows,changedCodes,settingsChanged);
 const reset=()=>{if(save.isPending||!leave())return false;save.reset();setState(initial());setErrors({});setSettingsError('');return true};
 const submit=async()=>{
  if(locked.current||save.isPending||readonly||!dirty||stale||uncertain)return null;
  const invalid=pnlErrors(state.draft);setErrors(invalid);
  if(Object.keys(invalid).length)return Object.keys(invalid)[0];
  for(const key of ['tax_rate','vat_rate'] as const){const value=state.draft.settings[key];if(value&&(!/^\d{1,3}(?:[.]\d{1,4})?$/.test(value)||Number(value)>100)){setSettingsError('Ставка должна быть от 0 до 100 %, до четырёх знаков после запятой.');return 'settings'}}
  locked.current=true;try{await save.mutateAsync()}catch{/* Keep the exact draft and observed version. */}finally{locked.current=false}return null;
 };
 return {form:state.draft,dirty,stale,readonly,errors,settingsError,changedCodes,settingsChanged,compositionChanged,rows:preview.rows,preview,save,line,custom,attach,remove,bulk,change,reset,submit,
  canAcceptSources:state.version===data.version,acceptSources:()=>{if(state.version===data.version)setState(current=>({...current,source_hash:data.source_hash,draft:{...current.draft,lines:current.draft.lines.map(row=>row.mode!=='auto'&&row.source_proof!==data.rows.find(source=>source.code===row.code)?.auto.basis_hash?{...row,verified:false}:row),custom_articles:current.draft.custom_articles.map(row=>row.source_proof!==data.rows.find(parent=>parent.code===row.parent_code)?.source_proof?{...row,verified:false}:row)}}))},
  reload:()=>reset(),uncertain};
}
export type PnlEditor=ReturnType<typeof usePnlEditor>;
