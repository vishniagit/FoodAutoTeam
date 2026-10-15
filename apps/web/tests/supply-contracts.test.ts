import {describe,expect,it} from 'vitest';
import {ordered,unquoted} from '../features/supply/Contracts';

describe('supplier contracts',()=>{
 it('finds remarks not quoted word for word',()=>{
  const text='Оплата 100% предоплата. Поставка в течение 30 дней.';
  expect(unquoted(text,[{source_quote:'100% предоплата'},{source_quote:'45 дней'},{source_quote:''}])).toEqual([1]);
 });
 it('puts severe remarks first, then by clause',()=>{
  const r=ordered([{clause:'delivery',severe:false},{clause:'quality',severe:true},{clause:'payment',severe:false}]);
  expect(r.map(x=>x.clause)).toEqual(['quality','payment','delivery']);
 });
});
