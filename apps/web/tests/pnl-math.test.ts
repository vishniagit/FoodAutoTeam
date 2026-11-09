import {describe,it,expect} from 'vitest';
import {draftRow,draftTotal,draftReport,planningTotal,cents} from '../features/finance/pnlMath';
import {pnlFixture} from './pnl-fixtures';
import type {PnlRow} from '../features/finance/pnl';
const own=(effect:'additional'|'detail',amount:string):PnlRow=>({...pnlFixture().rows[1],code:'custom:'+effect,parent_code:'cogs',contributing:effect==='additional',amount,complete:true});
describe('P&L exact draft arithmetic',()=>{
 it('uses integer kopecks even above the safe floating point range',()=>{
  const data=pnlFixture();data.rows[0].amount='9007199254740991.99';data.rows[1].amount='0.01';
  expect(draftTotal(data.totals[0],data.rows).amount).toBe('9007199254740991.98');
  expect(cents('1,005')).toBeNull();
 });
 it('uses server membership, ignores unrelated rows and does not count a detail twice',()=>{
  const data=pnlFixture(),total=draftTotal(data.totals[0],[...data.rows,own('additional','10.01'),own('detail','50.00')]);
  expect(total.amount).toBe('790.10');expect(total.row_codes).toEqual(['sales','cogs','custom:additional']);
 });
 it('keeps an unknown source unknown when a manual correction is entered',()=>{
  const row=pnlFixture().rows[2];row.manual={mode:'add',amount:'12.00',source_note:'Документ',verified:true,source_proof:'current-taxes'};
  expect(draftRow(row)).toMatchObject({amount:null,complete:false});
 });
 it('distinguishes confirmed zero from an empty or invalid input',()=>{
  const row=pnlFixture().rows[2];row.manual={mode:'replace',amount:'0',source_note:'Подтверждение',verified:true,source_proof:'current-taxes'};
  expect(draftRow(row)).toMatchObject({amount:'0.00',complete:true,status:'confirmed_zero'});
  row.manual.amount='';expect(draftRow(row)).toMatchObject({amount:null,complete:false});
 });
 it('retains a stale manual total and requires its current source proof',()=>{
  const row=pnlFixture().rows[0];row.manual={mode:'replace',amount:'900.01',source_note:'Документ',verified:true,source_proof:'old'};row.manual_stale=true;
  expect(draftRow(row)).toMatchObject({amount:'900.01',complete:false,manual_stale:true});
  row.manual.source_proof=row.auto.basis_hash;expect(draftRow(row)).toMatchObject({amount:'900.01',complete:true,manual_stale:false});
 });
 it('does not treat a first manual input as a changed external source',()=>{
  const row=pnlFixture().rows[0];row.manual={mode:'replace',amount:'900.01',source_note:'Документ',verified:false,source_proof:null};
  expect(draftRow(row)).toMatchObject({manual_stale:false,complete:false,amount:'900.01'});
 });
 it('does not guess formulas when the server did not supply row codes',()=>{
  const data=pnlFixture(),total={...data.totals[0],row_codes:undefined};expect(draftTotal(total,[])).toBe(total);
 });
 it('recalculates a total after removing an additional article',()=>{
  const data=pnlFixture();data.totals[0].row_codes?.push('custom:removed');data.totals[0].amount='700.00';data.rows.push({...own('additional','100.11'),code:'custom:removed',custom:{article_id:'removed',catalog_version:1,name:'Удалена',parent_code:'cogs',group:'goods',sign:-1,effect:'additional',amount:'100.11',source_note:'Акт',verified:true,source_proof:null}});
  expect(draftReport(data,data.rows.filter(row=>row.code!=='custom:removed'),new Set(['custom:removed'])).totals[0].amount).toBe('800.11');
 });
 it('keeps a missing server operand unknown',()=>{const data=pnlFixture();expect(draftTotal(data.totals[0],data.rows.filter(row=>row.code!=='cogs'))).toMatchObject({amount:null,complete:false,known_count:1})});
 it('marks a partial sum preliminary and keeps missing taxes unknown',()=>{
  const data=pnlFixture(),total=draftTotal(data.totals[1],data.rows);expect(total).toMatchObject({amount:null,draft_amount:'800.11',known_count:2,complete:false});
 });
 it('plans custom additional rows while excluding detail and leaves an empty plan unknown',()=>{
  const data=pnlFixture(),rows=[...data.rows,own('additional','10'),own('detail','50')];
  expect(planningTotal(data.totals[0],rows,{sales:'100.03',cogs:'20.01','custom:additional':'1.01','custom:detail':'50'})).toBe('79.01');
  expect(planningTotal(data.totals[0],rows,{})).toBeNull();
 });
});
