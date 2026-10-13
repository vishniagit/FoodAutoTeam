import {describe,expect,it} from 'vitest';
import {age} from '../features/sales/Questions';
describe('question age',()=>{
 it('shows hours under two days and days after',()=>{
  expect(age(null)).toBe('');expect(age(0)).toBe('меньше часа');expect(age(37)).toBe('37 ч');
  expect(age(48)).toBe('2 дня');expect(age(24*5)).toBe('5 дней');expect(age(24*21)).toBe('21 день');
 });
});
