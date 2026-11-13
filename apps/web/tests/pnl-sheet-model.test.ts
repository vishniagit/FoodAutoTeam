import {describe,it,expect} from 'vitest';
import type {PnlReport,PnlRow} from '../features/finance/pnl';
import {sheetAttach,sheetCellAmount,sheetChangedCells,sheetDraft,sheetFrame,sheetInput,sheetPaste,sheetPayload,sheetPreview,sheetRestoreCell,sheetRows,sheetSetCells,sheetText,sheetTotal,sheetVisibleRows} from '../features/finance/pnlSheetModel';
import {pnlFixture} from './pnl-fixtures';

function report(month='2026-10'):PnlReport{return {...pnlFixture(),month,layout:[{kind:'row',code:'sales'},{kind:'row',code:'cogs'},{kind:'total',code:'gross_profit'},{kind:'row',code:'taxes'},{kind:'total',code:'net_profit'}]}}
function custom(data:PnlReport,effect:'detail'|'additional'='detail'):PnlRow{return {...data.rows[1],code:'custom:rent',label:'Расшифровка',parent_code:'cogs',contributing:effect==='additional',amount:'50.01',complete:true,custom:{article_id:'rent',catalog_version:2,name:'Расшифровка',parent_code:'cogs',group:'goods',sign:-1,effect,amount:'50.01',source_note:'Акт поставщика',verified:true,source_proof:data.rows[1].source_proof??null}}}

describe('interactive P&L sheet drafts and exact atomic payloads',()=>{
 it('treats typed actual amount as the displayed total and removes verification without discarding its basis or split',()=>{
  const data=report();data.rows[1]={...data.rows[1],amount:'210.02',manual:{mode:'add',amount:'10.01',source_note:'Первичный акт',verified:true,source_proof:'current-cogs'},allocation:{ozon:'10.01'}};
  const initial=sheetDraft([data]),next=sheetSetCells([data],initial,'actual',[{month:data.month,code:'cogs',value:'220,03'}]);
  expect(sheetText(data,initial[data.month],'actual','cogs')).toBe('210.02');
  expect(sheetInput(data,next[data.month],'cogs')).toMatchObject({mode:'replace',amount:'220,03',verified:false,source_note:'Первичный акт',allocation:{ozon:'10.01'}});
  expect(sheetPreview(data,next[data.month]).rows[1].amount).toBe('220.03');
  expect(()=>sheetPayload([data],next,'actual','Уточнение акта','key')).toThrow(/по площадкам/);
 });
 it('builds only changed months and preserves untouched settings, custom details and manual lines',()=>{
  const september=report('2026-09'),october=report();october.rows.push(custom(october));october.rows[0].manual={mode:'replace',amount:'1000.12',source_note:'Проверенный акт',verified:true,source_proof:'current-sales'};
  const initial=sheetDraft([september,october]),next=sheetSetCells([september,october],initial,'actual',[{month:october.month,code:'cogs',value:'220,01'}]);
  const result=sheetPayload([september,october],next,'actual','  Акт за октябрь  ','request-uuid');
  expect(result).toMatchObject({request_key:'request-uuid',reason:'Акт за октябрь',mode:'actual'});expect(result.months).toHaveLength(1);
  expect(result.months[0]).toMatchObject({month:'2026-10',version:2,source_hash:'hash-2',settings:{tax_rate:null,vat_rate:null,tax_effective_from:null},custom_articles:[{article_id:'rent',effect:'detail',amount:'50.01',verified:true}]});
  expect(result.months[0].lines).toEqual(expect.arrayContaining([expect.objectContaining({code:'cogs',mode:'replace',amount:'220.01',source_note:'  Акт за октябрь  ',verified:false}),expect.objectContaining({code:'sales',source_note:'Проверенный акт',verified:true})]));
 });
 it('keeps blank and invalid amounts different from an explicitly entered zero',()=>{
  const data=report(),initial=sheetDraft([data]);expect(sheetCellAmount(data,initial[data.month],'actual','taxes')).toBeNull();
  const blank=sheetSetCells([data],initial,'actual',[{month:data.month,code:'taxes',value:''}]);expect(()=>sheetPayload([data],blank,'actual','Акт отсутствия','k')).toThrow(/двух знаков/);
  const zero=sheetSetCells([data],initial,'actual',[{month:data.month,code:'taxes',value:'0'}]);expect(sheetCellAmount(data,zero[data.month],'actual','taxes')).toBe('0.00');
  expect(sheetPayload([data],zero,'actual','Акт отсутствия','k').months[0].lines).toEqual(expect.arrayContaining([expect.objectContaining({code:'taxes',amount:'0',verified:false})]));
 });
 it('never modifies closed months and shows the frozen saved actual amount',()=>{
  const data={...report(),status:'closed' as const};data.rows[1]={...data.rows[1],amount:'321.09',manual:{mode:'replace',amount:'200.00',source_note:'Старый акт',verified:true}};
  const initial=sheetDraft([data]),next=sheetSetCells([data],initial,'actual',[{month:data.month,code:'cogs',value:'999'}]);expect(next).toEqual(initial);expect(sheetText(data,next[data.month],'actual','cogs')).toBe('321.09');expect(sheetPreview(data,next[data.month])).toBe(data);
 });
 it('keeps exact integer kopecks and leaves a partial total explicitly incomplete',()=>{
  const data=report(),draft=sheetSetCells([data],sheetDraft([data]),'actual',[{month:data.month,code:'sales',value:'9007199254740991.99'},{month:data.month,code:'cogs',value:'0.01'}]);
  expect(sheetTotal(data,draft[data.month],'actual','gross_profit')).toBe('9007199254740991.98');
  expect(sheetPreview(data,draft[data.month]).totals[1]).toMatchObject({amount:null,draft_amount:'9007199254740991.98',complete:false});
 });
 it('expands a custom hierarchy without counting detail twice and invalidates its confirmation when parent changes',()=>{
  const data=report();data.rows.push(custom(data));const draft=sheetDraft([data]),rows=sheetRows([data],draft);
  expect(sheetVisibleRows(rows,new Set()).some(row=>row.code==='custom:rent')).toBe(false);expect(sheetVisibleRows(rows,new Set(['cogs'])).map(row=>row.code)).toContain('custom:rent');
  expect(sheetVisibleRows(rows,new Set(),'Расшифровка').map(row=>row.code)).toEqual(['cogs','custom:rent','gross_profit','net_profit']);
  expect(sheetTotal(data,draft[data.month],'budget','gross_profit')).toBe('950.00');
  const edited=sheetSetCells([data],draft,'actual',[{month:data.month,code:'cogs',value:'220.01'}]);expect(sheetPreview(data,edited[data.month]).rows.find(row=>row.code==='custom:rent')).toMatchObject({manual_stale:true,complete:false});
 });
 it('attaches catalog articles only to selected open months with an explicit contribution effect',()=>{
  const reports=[{...report('2026-08'),status:'closed' as const},report('2026-09'),report()],initial=sheetDraft(reports),article={id:'new',name:'Сертификация',parent_code:'cogs',active:true,version:7};
  const next=sheetAttach(reports,initial,article,'detail',['2026-08','2026-10']);expect(next['2026-08']).toEqual(initial['2026-08']);expect(next['2026-09']).toEqual(initial['2026-09']);
  expect(next['2026-10'].actual.custom_articles[0]).toMatchObject({catalog_version:7,effect:'detail',amount:'',verified:false});expect(sheetChangedCells(reports,next,'actual')).toEqual([{month:'2026-10',code:'custom:new'}]);
  expect(sheetAttach(reports,next,article,'additional',['2026-10'])).toEqual(next);
 });
 it('previews a rectangular paste across article rows while skipping calculated totals, closed cells and blanks',()=>{
  const reports=[{...report('2026-09'),status:'closed' as const},report()],draft=sheetDraft(reports),rows=sheetRows(reports,draft);
  const preview=sheetPaste('210,25\t220.75\n\t0',reports,draft,'actual',rows,{month:'2026-09',code:'cogs'});
  expect(preview.map(cell=>cell.code)).toEqual(['cogs','cogs','taxes','taxes']);expect(preview[0].error).toMatch(/закрыт/);expect(preview[1]).toMatchObject({month:'2026-10',value:'220.75',error:null});expect(preview[3]).toMatchObject({code:'taxes',value:'0',error:null});
  expect(sheetPaste(' ',[report()],sheetDraft([report()]),'actual',sheetRows([report()]),{month:'2026-10',code:'cogs'})[0].error).toMatch(/Пустая/);
 });
 it('restores only the focused cell, preserving changes elsewhere and original metadata',()=>{
  const data=report(),initial=sheetDraft([data]),next=sheetSetCells([data],initial,'actual',[{month:data.month,code:'cogs',value:'240'},{month:data.month,code:'taxes',value:'10'}]),restored=sheetRestoreCell(next,initial,'actual',{month:data.month,code:'cogs'});
  expect(sheetInput(data,restored[data.month],'cogs')).toEqual(sheetInput(data,initial[data.month],'cogs'));expect(sheetInput(data,restored[data.month],'taxes')?.amount).toBe('10');
 });
 it('saves budget as an array with budget_version and forecast with its observed source proof, retaining other overrides',()=>{
  const data=report(),initial=sheetDraft([data]),budget=sheetSetCells([data],initial,'budget',[{month:data.month,code:'cogs',value:'260,01'}]);
  expect(sheetPayload([data],budget,'budget','Рабочий план','k').months[0]).toEqual({month:data.month,budget_version:3,lines:[{code:'sales',amount:'1200.00'},{code:'cogs',amount:'260.01'}]});
  const forecast=sheetSetCells([data],initial,'forecast',[{month:data.month,code:'cogs',value:'230.10'}]);expect(sheetPayload([data],forecast,'forecast','Прогноз по акту','k').months[0]).toEqual({month:data.month,version:4,source_proof:'forecast-proof',lines:[{code:'sales',amount:'1300.00'},{code:'cogs',amount:'230.10'}]});
 });
 it('uses the automatic forecast only for blank overrides and keeps missing plan cells unknown',()=>{
  const data=report();data.forecast!.automatic_lines={cogs:'240.02'};const initial=sheetDraft([data]);expect(sheetCellAmount(data,initial[data.month],'forecast','cogs')).toBe('240.02');expect(sheetCellAmount(data,initial[data.month],'budget','taxes')).toBeNull();
  const next=sheetSetCells([data],initial,'forecast',[{month:data.month,code:'cogs',value:'0'}]);expect(sheetCellAmount(data,next[data.month],'forecast','cogs')).toBe('0');
 });
 it('requires a reason and refuses a batch when there are no changed cells',()=>{
  const data=report(),initial=sheetDraft([data]);expect(()=>sheetPayload([data],initial,'actual','Документ','k')).toThrow(/Нет изменённых/);expect(()=>sheetPayload([data],initial,'actual','  ','k')).toThrow(/причину/);
 });
 it('derives one indexed frame for 12 months with 100 bound custom articles and preserves standalone arithmetic in every mode',()=>{
  const reports=Array.from({length:12},(_,index)=>{const data=report('2026-'+String(index+1).padStart(2,'0'));data.rows.push(...Array.from({length:100},(_,i)=>{const row=custom(data,i%2?'detail':'additional');return {...row,code:'custom:scale-'+i,custom:{...row.custom!,article_id:'scale-'+i}}}));return data});
  const draft=sheetSetCells(reports,sheetDraft(reports),'actual',[{month:'2026-12',code:'cogs',value:'250,09'}]);draft['2026-12'].budget['custom:scale-0']='3.01';draft['2026-12'].forecast.cogs='260.01';
  for(const mode of ['actual','budget','forecast'] as const){const frame=sheetFrame(reports,draft,mode);expect(frame.changedCells).toEqual(sheetChangedCells(reports,draft,mode));for(const data of reports){const view=frame.months[data.month];expect(view.rows.size).toBe(103);expect(view.inputs.size).toBe(103);expect(view.preview).toEqual(sheetPreview(data,draft[data.month]));for(const total of data.totals)expect(view.totals.get(total.key)).toBe(sheetTotal(data,draft[data.month],mode,total.key))}}
  // Derivation has no persistent cache keyed only by object identity.
  draft['2026-12'].actual.lines.find(row=>row.code==='cogs')!.amount='270.11';expect(sheetFrame(reports,draft,'actual').months['2026-12'].rows.get('cogs')?.amount).toBe('270.11');
 });
});
