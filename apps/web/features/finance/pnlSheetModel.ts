import type {PnlReport,PnlRow,PnlManual,PnlCustom,PnlArticle} from './pnl';
import {pnlDraft,pnlErrors,pnlPayload,type PnlDraft} from './pnlEditor';
import {cents,draftReport,draftRow,exactInput,planningTotal} from './pnlMath';

export type PnlSheetMode='actual'|'budget'|'forecast';
export type PnlSheetMonthDraft={actual:PnlDraft;budget:Record<string,string>;forecast:Record<string,string>};
export type PnlSheetDraft=Record<string,PnlSheetMonthDraft>;
export type PnlSheetRow={kind:'article'|'total';code:string;label:string;parent_code?:string;sign:number;depth:number;custom?:PnlCustom};
export type PnlSheetCell={month:string;code:string};
export type PnlSheetPatch=PnlSheetCell&{value:string};
export type PnlSheetBatch={request_key:string;reason:string;mode:PnlSheetMode;months:Record<string,unknown>[]};
export type PnlSheetSaveResult={request_key:string;mode:PnlSheetMode;months:PnlReport[];changed_cells:number;actor:string;created_at:string};
type SheetInput=PnlDraft['lines'][number]|PnlDraft['custom_articles'][number];
export type PnlSheetMonthFrame={preview:PnlReport;rows:Map<string,PnlRow>;sources:Map<string,PnlRow>;inputs:Map<string,SheetInput>;changed:Set<string>;totals:Map<string,string|null>;totalStates:Map<string,PnlReport['totals'][number]>};
export type PnlSheetFrame={months:Record<string,PnlSheetMonthFrame>;changedCells:PnlSheetCell[]};

const clone=<T,>(value:T):T=>JSON.parse(JSON.stringify(value)) as T;
export function sheetDraft(reports:PnlReport[]):PnlSheetDraft{return Object.fromEntries(reports.map(report=>[report.month,{actual:pnlDraft(report),budget:{...(report.budget?.lines??{})},forecast:{...(report.forecast?.lines??{})}}]))}
export const sheetLocked=(report:PnlReport)=>!report.can_write||report.status==='closed';
export function sheetInput(report:PnlReport,draft:PnlSheetMonthDraft,code:string){return code.startsWith('custom:')?draft.actual.custom_articles.find(row=>'custom:'+row.article_id===code):draft.actual.lines.find(row=>row.code===code)}
const originalInput=(row:PnlRow|undefined):SheetInput|undefined=>row?row.custom?{...row.custom,amount:row.custom.amount??''}:{code:row.code,...row.manual,amount:row.manual.amount??'',allocation:row.allocation??null}:undefined;
const sameInput=(input:SheetInput|undefined,row:PnlRow|undefined)=>JSON.stringify(input)===JSON.stringify(originalInput(row));
export function sheetChanged(report:PnlReport,draft:PnlSheetMonthDraft,mode:PnlSheetMode,code:string){
 if(mode==='actual')return !sameInput(sheetInput(report,draft,code),report.rows.find(row=>row.code===code));
 const original=mode==='budget'?report.budget?.lines:report.forecast?.lines;
 return (draft[mode][code]??'')!==(original?.[code]??'');
}
export function sheetMonthRows(report:PnlReport,draft:PnlSheetMonthDraft):PnlRow[]{
 const savedRows=new Map(report.rows.filter(row=>row.custom).map(row=>[row.custom!.article_id,row])),children=new Map<string,PnlDraft['custom_articles']>();
 for(const row of draft.actual.custom_articles){const siblings=children.get(row.parent_code);if(siblings)siblings.push(row);else children.set(row.parent_code,[row])}
 return report.rows.filter(row=>!row.custom).flatMap(parent=>[parent,...(children.get(parent.code)??[]).map(custom=>{
 const saved=savedRows.get(custom.article_id);
 return {...(saved??{code:'custom:'+custom.article_id,label:custom.name,parent_code:custom.parent_code,group:custom.group,sign:custom.sign,source_proof:parent.source_proof,auto:{amount:null,complete:false,source:'Ручная статья месяца',href:'/finance/pnl/manual?month='+report.month},manual:{mode:'replace' as const,amount:null,source_note:'',verified:false},amount:null,complete:false}),custom,contributing:custom.effect==='additional'};
 })])}
export function sheetChangedCells(reports:PnlReport[],draft:PnlSheetDraft,mode:PnlSheetMode){return reports.flatMap(report=>sheetMonthRows(report,draft[report.month]).filter(row=>sheetChanged(report,draft[report.month],mode,row.code)).map(row=>({month:report.month,code:row.code})))}
export function sheetPreview(report:PnlReport,draft:PnlSheetMonthDraft):PnlReport{
 if(report.status==='closed')return report;
 const all=sheetMonthRows(report,draft),sources=new Map(report.rows.map(row=>[row.code,row])),inputs=inputMap(draft),changed=new Set(all.filter(row=>!sameInput(inputs.get(row.code),sources.get(row.code))).map(row=>row.code));
 return previewMonth(report,all,inputs,changed);
}
const inputMap=(draft:PnlSheetMonthDraft):Map<string,SheetInput>=>new Map([...draft.actual.lines.map(row=>[row.code,row] as [string,SheetInput]),...draft.actual.custom_articles.map(row=>['custom:'+row.article_id,row] as [string,SheetInput])]);
function previewMonth(report:PnlReport,all:PnlRow[],inputs:Map<string,SheetInput>,changed:Set<string>):PnlReport{
 if(report.status==='closed')return report;
 const rows=all.map(row=>{
  const input=inputs.get(row.code);
  if(!input)return row;
  if(!changed.has(row.code))return row.custom&&row.parent_code&&changed.has(row.parent_code)?{...row,complete:false,manual_stale:true,status:'partial' as const}:row;
  const next=row.custom?{...row,custom:{...row.custom,...input} as PnlCustom}:{...row,manual:{...row.manual,...input} as PnlManual};
  const result=draftRow(next);return row.custom&&row.parent_code&&changed.has(row.parent_code)?{...result,complete:false,manual_stale:true,status:'partial' as const}:result;
 });
 return draftReport(report,rows,changed);
}
/** One immutable render snapshot. No cross-render cache can retain a mutated input or another session. */
export function sheetFrame(reports:PnlReport[],draft:PnlSheetDraft,mode:PnlSheetMode):PnlSheetFrame{
 const months:Record<string,PnlSheetMonthFrame>={},changedCells:PnlSheetCell[]=[];
 for(const report of reports){
  const month=draft[report.month],sources=new Map(report.rows.map(row=>[row.code,row])),inputs=inputMap(month),all=sheetMonthRows(report,month),actualChanged=new Set(all.filter(row=>!sameInput(inputs.get(row.code),sources.get(row.code))).map(row=>row.code));
  const changed=mode==='actual'?actualChanged:new Set(all.filter(row=>(month[mode][row.code]??'')!==((mode==='budget'?report.budget?.lines:report.forecast?.lines)?.[row.code]??'')).map(row=>row.code));
  const preview=previewMonth(report,all,inputs,actualChanged),values=mode==='forecast'?{...report.forecast?.automatic_lines,...Object.fromEntries(Object.entries(month.forecast).filter(([,value])=>value.trim()))}:month.budget;
  months[report.month]={preview,rows:new Map(preview.rows.map(row=>[row.code,row])),sources,inputs,changed,totalStates:new Map(preview.totals.map(total=>[total.key,total])),totals:new Map(preview.totals.map(total=>[total.key,mode==='actual'?total.amount??(total.known_count?total.draft_amount:null):planningTotal(total,preview.rows,values)]))};
  for(const code of changed)changedCells.push({month:report.month,code});
 }
 return {months,changedCells};
}
export function sheetText(report:PnlReport,draft:PnlSheetMonthDraft,mode:PnlSheetMode,code:string){
 const row=sheetMonthRows(report,draft).find(row=>row.code===code);if(!row)return '';
 if(mode!=='actual')return draft[mode][code]??'';
 if(report.status==='closed')return report.rows.find(row=>row.code===code)?.amount??'';
 const input=sheetInput(report,draft,code);
 if(input&&('mode'in input?input.mode==='replace':true))return input.amount??'';
 return sheetPreview(report,draft).rows.find(item=>item.code===code)?.amount??'';
}
export function sheetCellAmount(report:PnlReport,draft:PnlSheetMonthDraft,mode:PnlSheetMode,code:string):string|null{
 if(mode==='actual')return sheetPreview(report,draft).rows.find(row=>row.code===code)?.amount??null;
 const value=draft[mode][code];return value?.trim()?cents(value)===null?null:exactInput(value):mode==='forecast'?report.forecast?.automatic_lines?.[code]??null:null;
}
export function sheetTotal(report:PnlReport,draft:PnlSheetMonthDraft,mode:PnlSheetMode,code:string){
 const preview=sheetPreview(report,draft),total=preview.totals.find(total=>total.key===code);if(!total)return null;
 if(mode==='actual')return total.amount??(total.known_count?total.draft_amount:null);
 const values=mode==='forecast'?{...report.forecast?.automatic_lines,...Object.fromEntries(Object.entries(draft.forecast).filter(([,value])=>value.trim()))}:draft.budget;
 return planningTotal(total,preview.rows,values);
}
export function sheetSetCells(reports:PnlReport[],draft:PnlSheetDraft,mode:PnlSheetMode,patches:PnlSheetPatch[]):PnlSheetDraft{
 const next=clone(draft);
 for(const patch of patches){
  const report=reports.find(report=>report.month===patch.month),month=next[patch.month];
  if(!report||!month||sheetLocked(report)||!sheetMonthRows(report,month).some(row=>row.code===patch.code))continue;
  if(mode!=='actual'){month[mode][patch.code]=patch.value;continue}
  const input=sheetInput(report,month,patch.code);if(!input)continue;
  Object.assign(input,{amount:patch.value,verified:false});if('mode'in input)input.mode='replace';
 }
 return next;
}
export function sheetPatchInput(reports:PnlReport[],draft:PnlSheetDraft,cell:PnlSheetCell,values:Record<string,unknown>):PnlSheetDraft{
 const report=reports.find(report=>report.month===cell.month);if(!report||sheetLocked(report))return draft;
 const next=clone(draft),input=sheetInput(report,next[cell.month],cell.code);if(!input)return draft;
 Object.assign(input,values);return next;
}
export function sheetRows(reports:PnlReport[],draft?:PnlSheetDraft):PnlSheetRow[]{
 const parents=new Map<string,PnlRow>(),children=new Map<string,PnlRow>(),totals=new Map<string,{key:string;label:string}>();
 for(const report of reports){for(const row of draft?sheetMonthRows(report,draft[report.month]):report.rows)(row.parent_code?children:parents).set(row.code,row);for(const total of report.totals)totals.set(total.key,total)}
 const ordered=reports.flatMap(report=>report.layout??[]),seen=new Set<string>(),result:PnlSheetRow[]=[];
 const append=(kind:'row'|'total',code:string)=>{
  if(seen.has(code))return;seen.add(code);
  if(kind==='total'){const total=totals.get(code);if(total)result.push({kind:'total',code,label:total.label,sign:1,depth:0});return}
  const row=parents.get(code);if(!row)return;
  result.push({kind:'article',code,label:row.label,sign:row.sign,depth:0});
  for(const child of children.values())if(child.parent_code===code)result.push({kind:'article',code:child.code,label:child.label,parent_code:code,sign:child.sign,depth:1,custom:child.custom});
 };
 if(ordered.length)for(const item of ordered)append(item.kind,item.code);
 for(const code of parents.keys())append('row',code);
 for(const code of totals.keys())append('total',code);
 return result;
}
export function sheetVisibleRows(rows:PnlSheetRow[],expanded:Set<string>,search=''){
 const query=search.trim().toLocaleLowerCase('ru'),matches=new Set(rows.filter(row=>(row.label+' '+row.code).toLocaleLowerCase('ru').includes(query)).flatMap(row=>[row.code,...(row.parent_code?[row.parent_code]:[])]));
 return rows.filter(row=>row.kind==='total'||(query?matches.has(row.code):!row.parent_code||expanded.has(row.parent_code)));
}
export function sheetAttach(reports:PnlReport[],draft:PnlSheetDraft,article:PnlArticle,effect:PnlCustom['effect'],months:string[]){
 const next=clone(draft);
 for(const report of reports){if(!months.includes(report.month)||sheetLocked(report))continue;const month=next[report.month],parent=report.rows.find(row=>row.code===article.parent_code);if(!parent||month.actual.custom_articles.some(row=>row.article_id===article.id))continue;
  month.actual.custom_articles.push({article_id:article.id,catalog_version:article.version,name:article.name,parent_code:parent.code,group:parent.group,sign:parent.sign,effect,amount:'',source_note:'',verified:false,source_proof:null});
 }
 return next;
}
export function sheetRestoreCell(draft:PnlSheetDraft,initial:PnlSheetDraft,mode:PnlSheetMode,cell:PnlSheetCell){
 const next=clone(draft),target=next[cell.month],before=initial[cell.month];if(!target||!before)return draft;
 if(mode!=='actual'){if(before[mode][cell.code]===undefined)delete target[mode][cell.code];else target[mode][cell.code]=before[mode][cell.code];return next}
 if(cell.code.startsWith('custom:')){const id=cell.code.slice(7),row=before.actual.custom_articles.find(row=>row.article_id===id);if(row)target.actual.custom_articles=target.actual.custom_articles.map(current=>current.article_id===id?clone(row):current)}
 else{const row=before.actual.lines.find(row=>row.code===cell.code);if(row)target.actual.lines=target.actual.lines.map(current=>current.code===cell.code?clone(row):current)}
 return next;
}
export function sheetPayload(reports:PnlReport[],draft:PnlSheetDraft,mode:PnlSheetMode,reason:string,requestKey:string):PnlSheetBatch{
 const changed=sheetChangedCells(reports,draft,mode),months=reports.filter(report=>changed.some(cell=>cell.month===report.month)).map(report=>{
  const value=clone(draft[report.month]);
  if(sheetLocked(report))throw new Error('Закрытый месяц доступен только для просмотра');
  if(mode==='actual'){
   for(const row of value.actual.lines)if(sheetChanged(report,value,mode,row.code)&&row.mode!=='auto'&&!row.source_note.trim())row.source_note=reason;
   for(const row of value.actual.custom_articles)if(sheetChanged(report,value,mode,'custom:'+row.article_id)&&!row.source_note.trim())row.source_note=reason;
   const errors=pnlErrors(value.actual);if(Object.keys(errors).length)throw new Error(Object.values(errors)[0].message);
   return {month:report.month,...pnlPayload(value.actual,report.version,report.source_hash)};
  }
  const lines=Object.entries(value[mode]).filter(([,amount])=>amount.trim()).map(([code,amount])=>{
   if(cents(amount)===null)throw new Error('Суммы — с точностью до копеек');return {code,amount:exactInput(amount)};
  });
  return mode==='budget'?{month:report.month,budget_version:report.budget?.version??0,lines}:{month:report.month,version:report.forecast?.version??0,source_proof:report.forecast?.current_source_proof??null,lines};
 });
 if(reason.trim().length<3)throw new Error('Укажите причину изменений: не менее трёх символов');
 if(!months.length)throw new Error('Нет изменённых ячеек');
 return {request_key:requestKey,reason:reason.trim(),mode,months};
}
export type PnlSheetPasteRow=PnlSheetPatch&{label:string;error:string|null;before:string;overwrites:boolean};
export function sheetPaste(text:string,reports:PnlReport[],draft:PnlSheetDraft,mode:PnlSheetMode,rows:PnlSheetRow[],start:PnlSheetCell):PnlSheetPasteRow[]{
 if(text.length>1024*1024||text.split('\n').length>1000)return [{...start,value:'',before:'',label:'Диапазон',overwrites:false,error:'Вставьте не больше 1000 строк и 1 МБ'}];
 const articles=rows.filter(row=>row.kind==='article'),startRow=articles.findIndex(row=>row.code===start.code),startMonth=reports.findIndex(report=>report.month===start.month);
 return text.replace(/\r/g,'').replace(/\n$/,'').split('\n').flatMap((line,y)=>line.split('\t').map((value,x)=>{
  const row=articles[startRow+y],report=reports[startMonth+x],cell={month:report?.month??'',code:row?.code??'',value};
  const input=row&&report?sheetInput(report,draft[report.month],row.code):undefined;
  const error=!row||!report?'За пределами диапазона':row.kind==='total'?'Итог рассчитывается системой':sheetLocked(report)?'Месяц закрыт или доступен только для просмотра':!sheetMonthRows(report,draft[report.month]).some(item=>item.code===row.code)?'Статья отсутствует в этом месяце':mode!=='actual'&&!report.rows.some(item=>item.code===row.code)?'Сначала сохраните статью в факте месяца':!value.trim()?'Пустая ячейка — пропустить':cents(value)===null?'Сумма не распознана':null;
  return {...cell,label:row?.label??'Вне таблицы',error,before:row&&report?sheetText(report,draft[report.month],mode,row.code):'',overwrites:!!input&&(mode==='actual'?('mode'in input?input.mode!=='auto':true):!!draft[report.month][mode][row!.code]?.trim())};
 }));
}
