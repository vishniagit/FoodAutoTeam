import {describe,expect,it} from 'vitest';
import {gap,ids,split,templates} from '../features/finance/SupplierPayments';

describe('supplier payments',()=>{
 it('splits the total exactly',()=>{
  expect(split('1000.01',[50,50])).toEqual(['500.01','500.00']);
  expect(split('99.99',[30,70])).toEqual(['30.00','69.99']);
  expect(split('100',[100])).toEqual(['100.00']);
 });
 it('offers schedules that add up',()=>{
  for(const t of templates('1234.57','2026-10-15','2026-11-01'))expect(gap('1234.57',t.stages)).toBe(0);
  const [,half]=templates('100','2026-10-15','2026-10-01');expect(half.stages[1].due_on).toBe('2026-10-15');
 });
 it('tells what is left to spread',()=>{
  expect(gap('1000',[{amount:'300'},{amount:'600'}])).toBe(10000);
  expect(gap('1000',[{amount:'300'},{amount:'800.5'}])).toBe(-10050);
  expect(gap('1000',[{amount:''},{amount:'1000'}])).toBe(0);
 });
 it('keeps stage ids and numbers new ones',()=>{
  expect(ids([{id:'s2'},{},{id:'s1'},{}])).toEqual(['s2','s3','s1','s4']);
  expect(ids([{},{}])).toEqual(['s1','s2']);
 });
});
