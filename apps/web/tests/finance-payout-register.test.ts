import {describe,expect,it} from 'vitest';
import {compare,waited} from '../features/finance/PayoutRegister';

describe('payout register',()=>{
 it('compares in kopecks',()=>{
  expect(compare('1050.00','1050')).toEqual({diff:0,kind:'equal'});
  expect(compare('1050.00','1000.10')).toEqual({diff:-4990,kind:'short'});
  expect(compare('0.30','0.31')).toEqual({diff:1,kind:'over'});
 });
 it('counts days waited',()=>{
  expect(waited('2026-10-11','2026-10-15')).toBe(4);
  expect(waited('2026-10-20','2026-10-15')).toBe(0);
 });
});
