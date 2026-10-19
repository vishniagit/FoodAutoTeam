import {describe,expect,it} from 'vitest';
import {markup,unit} from '../features/finance/LotCosts';

describe('lot costs',()=>{
 it('counts unit cost like the server',()=>{
  expect(unit(30,'20.00',[{amount:'150'},{amount:'10.01'}])).toEqual({total:760.01,unit:25.33});
  expect(unit(0,'20',[])).toBe(null);
  expect(unit(3,'0.10',[])).toEqual({total:0.3,unit:0.1});
  expect(unit(2,'20',[{amount:'NaN'}])).toBeNull();
  expect(unit(2,'20',[{amount:'-1'}])).toBeNull();
  expect(unit(2,'20',[{amount:'1.001'}])).toBeNull();
 });
 it('shows the markup over purchase',()=>{
  expect(markup('20','25.33')).toBe(27);
  expect(markup('0','5')).toBe(null);
 });
});
