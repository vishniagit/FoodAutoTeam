import {describe,expect,it} from 'vitest';
import {replaces,terms} from '../features/supply/Sourcing';

describe('who supplies',()=>{
 it('takes empty terms from the supplier',()=>{
  expect(terms({lead_days:12,moq:null,pack_units:null},{lead_days:30,moq:100,pack_size:10})).toBe('срок 12 дн. · от 100 шт. · кратно 10');
  expect(terms({lead_days:null,moq:null,pack_units:1})).toBe('');
 });
 it('says which primary is replaced',()=>{
  const item={primary_id:'b1',bindings:[{id:'b1',supplier_id:'s1'},{id:'b2',supplier_id:'s2'}]};
  expect(replaces(item,'s2','primary')?.id).toBe('b1');
  expect(replaces(item,'s1','primary')).toBe(null);
  expect(replaces(item,'s2','reserve')).toBe(null);
  expect(replaces({primary_id:null,bindings:[]},'s2','primary')).toBe(null);
 });
});
