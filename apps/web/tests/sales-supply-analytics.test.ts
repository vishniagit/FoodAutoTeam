import {describe,expect,it} from 'vitest';
import {salesMovement,salesSummary} from '../features/sales/analytics';
import {orderSummary,supplyAnalytics} from '../features/workspace/supplyAnalytics';

describe('sales deviations',()=>{
 const products=[{name:'Рост',revenue:'150',previous_revenue:'100'},{name:'Падение',revenue:'-20',previous_revenue:'100'},{name:'Новый',revenue:'40',previous_revenue:'0'},{name:'Без изменений',revenue:'80',previous_revenue:'80'}];
 it('ranks by absolute impact and preserves negative net sales',()=>{
  expect(salesMovement(products)).toEqual([{name:'Падение',value:-120},{name:'Рост',value:50},{name:'Новый',value:40}]);
  expect(salesMovement(products,'growth').map(p=>p.value)).toEqual([50,40]);
  expect(salesMovement(products,'drop').map(p=>p.value)).toEqual([-120]);
 });
 it('uses inclusive calendar days and counts new products without division by zero',()=>{
  expect(salesSummary(products,'2026-10-01','2026-10-14','1400')).toEqual({days:14,daily:100,growth:2,drop:1});
  expect(salesSummary([],'2026-10-14','2026-10-14','-30').daily).toBe(-30);
  expect(salesSummary([],'2026-10-14','2026-10-13','0').daily).toBeNull();
 });
 it('shows at most six changes and handles empty sales',()=>{
  expect(salesMovement(Array.from({length:8},(_,i)=>({name:String(i),revenue:String(i),previous_revenue:'0'})))).toHaveLength(6);
  expect(salesMovement([])).toEqual([]);
 });
});
describe('supply and order priorities',()=>{
 const item=(name:string,quantity:number|null,days_stock:string|null,lead_days=5,supplier_id:string|null='supplier')=>({name,quantity,days_stock,lead_days,supplier_id});
 it('counts only positive known recommendations and does not assume unknown stock is zero',()=>{
  const result=supplyAnalytics([item('Срочно',20,'2',7,null),item('К поставке',30,'5'),item('Позже',40,'10'),item('Без дней',10,null),item('Достаточно',0,'2'),item('Без расчёта',null,null)]);
  expect(result).toMatchObject({quantity:100,urgent:2,noSupplier:1});
  expect(result.ranking.map(p=>p.name)).toEqual(['Срочно','К поставке','Позже']);
  expect(result.ranking[0]).toMatchObject({value:2,comparison:7,color:'var(--chart-5)'});
 });
 it('prioritizes the gap to the supplier lead time, rather than stock days alone',()=>{
  expect(supplyAnalytics([item('Два дня',10,'2',1),item('Десять дней',10,'10',20)]).ranking.map(p=>p.name)).toEqual(['Десять дней','Два дня']);
 });
 it('excludes closed and draft orders from obligations and uses the server snapshot date',()=>{
  expect(orderSummary([{status:'approved',outstanding:10,expected_on:'2026-10-13'},{status:'in_transit',outstanding:20,expected_on:'2026-10-14'},{status:'approved',outstanding:0,expected_on:'2026-10-01'},{status:'received',outstanding:30,expected_on:'2026-10-01'},{status:'cancelled',outstanding:40,expected_on:'2026-10-01'},{status:'draft',outstanding:50,expected_on:'2026-10-01'}],'2026-10-14T10:00:00Z')).toEqual({open:3,outstanding:30,unknown:0,overdue:1});
 });
 it('keeps missing outstanding quantities distinguishable from known zero',()=>{
  expect(orderSummary([{status:'approved'},{status:'approved',outstanding:null},{status:'in_transit',outstanding:0}],'2026-10-14')).toMatchObject({outstanding:0,unknown:2,overdue:0});
  expect(supplyAnalytics([])).toMatchObject({quantity:0,urgent:0,noSupplier:0,ranking:[]});
 });
});
