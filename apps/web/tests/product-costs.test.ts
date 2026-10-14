import {describe,expect,it} from 'vitest';
import {amount,parse} from '../features/products/Costs';
describe('cost paste',()=>{
 const rows=[{id:'a',code:'1201010201',ean:'4620440670029'},{id:'b',code:'ОВЕС2',ean:null}];
 it('reads Excel columns, semicolons, commas and spaces',()=>{
  const r=parse('1201010201\t85,50\nовес2; 1 200 ₽\n4620440670029\t99\n',rows);
  expect(r.found).toEqual({a:'99',b:'1200'});expect(r.unknown).toEqual([]);expect(r.bad).toEqual([]);});
 it('reports unknown codes and bad amounts',()=>{
  const r=parse('999\t10\n1201010201\tноль\nтолько артикул',rows);
  expect(r.unknown).toEqual(['999']);expect(r.bad).toHaveLength(2);expect(r.found).toEqual({});});
 it('accepts positive amounts with up to two decimals',()=>{
  expect(amount('85,5')).toBe('85.5');expect(amount('0')).toBeNull();expect(amount('1,234')).toBeNull();expect(amount('12 р.')).toBe('12');});
});
