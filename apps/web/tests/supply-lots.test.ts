import {describe,expect,it} from 'vitest';
import {base64,free,left,reference} from '../features/supply/Lots';

describe('lots',()=>{
 it('says how much shelf life is left',()=>{
  expect(left(12)).toBe('осталось 12 дн.');
  expect(left(0)).toBe('истекает сегодня');
  expect(left(-3)).toBe('истёк 3 дн. назад');
 });
 it('counts what is still free to write off',()=>{
  expect(free({remaining:20,disposals:[{quantity:5,status:'pending'},{quantity:3,status:'executed'},{quantity:4,status:'approved'},{quantity:9,status:'rejected'}]})).toBe(11);
  expect(free({remaining:2,disposals:[{quantity:5,status:'pending'}]})).toBe(0);
 });
 it('makes a readable request number',()=>{
  expect(reference('2026-10-15','ab12cd')).toBe('СП-261015-AB12');
 });
 it('takes base64 out of a data URL',()=>{
  expect(base64('data:image/png;base64,iVBORw0')).toBe('iVBORw0');
  expect(base64('abc')).toBe('abc');
 });
});
