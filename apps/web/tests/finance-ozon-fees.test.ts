import {describe,expect,it} from 'vitest';
import {dearer,feesRows,schemeNote,trendNote,type FeeItem,type OzonFees} from '../features/finance/OzonFees';
import {focus} from '../features/products/ProductFocus';
import {digest} from '../features/sales/Focus';
import {money} from '../lib/format';

const shares={units:30,returns:0,revenue:'30000',price:'1000',commission:'12000',commission_pct:40,logistics:'4000',logistics_pct:13.3,logistics_unit:'133',other:'300',other_pct:1,payout:'13700',payout_pct:45.7,payout_unit:'457'};
const item=(x:Partial<FeeItem>):FeeItem=>({...shares,id:'p',code:'1',name:'Сгущенка',photo_url:null,linked:true,schemes:{fbs:{units:20,logistics_unit:'150'},fbo:{units:10,logistics_unit:'100'}},fbs_diff:'50',fbs_extra:'1000',...x});
const fees=(items:FeeItem[],change=1.8):OzonFees=>({connected:true,complete:true,since:'2026-09-18',until:'2026-10-15',days:28,min_units:10,total:{...shares,schemes:items[0].schemes},lines:[],shared:'0',
 fbs:{products:1,extra:'1000'},weeks:[],trend:{weeks:4,first:37.7,last:37.7+change,change},items});

describe('ozon fees',()=>{
 it('names logistics by scheme and the commission trend',()=>{
  expect(schemeNote(item({}))).toBe(`FBS ${money('150')} · FBO ${money('100')}`);
  expect(schemeNote(item({schemes:{fbs:{units:0,logistics_unit:null},fbo:{units:10,logistics_unit:'100'}}}))).toBe(`FBO ${money('100')}`);
  expect(trendNote({weeks:4,first:37.7,last:39.5,change:1.8})).toBe('Комиссия выросла: 37,7 % выручки в первые 4 недели против 39,5 % в последние 4 — +1,8\u00a0п.\u00a0п.');
  expect(trendNote({weeks:4,first:39.5,last:39.3,change:-0.2})!.startsWith('Комиссия почти не менялась')).toBe(true);
  expect(trendNote(null)).toBeNull();
 });
 it('lists products dearer from own warehouse first by extra and exports rows',()=>{
  const list=dearer([item({id:'a',fbs_extra:'300'}),item({id:'b',fbs_extra:'0'}),item({id:'c',fbs_extra:null}),item({id:'d',fbs_extra:'900'})]);
  expect(list.map(i=>i.id)).toEqual(['d','a']);
  expect(feesRows([item({commission_pct:39.5})])[1]).toEqual(['1','Сгущенка','30','1000','30000','12000','39,5','4000','133','150','100','300','13700','45,7']);
 });
 it('feeds the week page and the product',()=>{
  const card=digest({fees:fees([item({})])})[0];
  expect(card.key).toBe('ozon-fees');expect(card.value).toBe('54,3 %');expect(card.tone).toBe('bad');expect(card.note).toContain('комиссия выросла на 1,8\u00a0п.\u00a0п.');
  expect(card.lines[0].note).toBe(`логистика FBS ${money('150')} · FBO ${money('100')} за шт.`);
  expect(digest({fees:fees([item({})],0.2)})[0].tone).toBe('info');
  expect(focus('p',{fees:item({})}).map(p=>p.key)).toEqual(['ozon-fbs']);
  expect(focus('p',{fees:item({fbs_diff:'10'})})).toEqual([]);
 });
});
