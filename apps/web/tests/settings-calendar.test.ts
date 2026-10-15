import {describe,expect,it} from 'vitest';
import {holidays,merge,working} from '../features/settings/Calendar';

describe('business calendar',()=>{
 it('lists fixed Russian holidays',()=>{
  const h=holidays(2027);expect(h).toHaveLength(14);expect(h.map(x=>x.date)).toContain('2027-11-04');expect(h.every(x=>!x.working)).toBe(true);
 });
 it('adds new days and keeps existing ones',()=>{
  const m=merge([{date:'2027-01-01',working:true,reason:'Дежурство'}],holidays(2027));
  expect(m[0]).toEqual({date:'2027-01-01',working:true,reason:'Дежурство'});expect(m).toHaveLength(14);
 });
 it('decides working days by exceptions first',()=>{
  const s={workweek:[0,1,2,3,4],overrides:[{date:'2026-10-17',working:true,reason:'Перенос'},{date:'2026-10-15',working:false,reason:'Праздник'}]};
  expect(working('2026-10-16',s)).toBe(true);expect(working('2026-10-18',s)).toBe(false);
  expect(working('2026-10-17',s)).toBe(true);expect(working('2026-10-15',s)).toBe(false);
 });
});
