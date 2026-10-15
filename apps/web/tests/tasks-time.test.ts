import {describe,expect,it} from 'vitest';
import {hm,typed} from '../features/tasks/TaskTime';
import {share} from '../features/team/TeamTime';
import {term} from '../features/tasks/Templates';

describe('time on tasks',()=>{
 it('says minutes in words',()=>{
  expect(hm(45)).toBe('45 мин');expect(hm(60)).toBe('1 ч');expect(hm(75)).toBe('1 ч 15 мин');expect(hm(0)).toBe('0 мин');
 });
 it('reads hours and minutes typed by a person',()=>{
  expect(typed('1,5','')).toBe(90);expect(typed('','20')).toBe(20);expect(typed('2','15')).toBe(135);
  expect(typed('','')).toBeNull();expect(typed('25','')).toBeNull();expect(typed('-1','30')).toBeNull();expect(typed('час','')).toBeNull();
 });
 it('shows shares without a misleading zero',()=>{
  expect(share(30,120)).toBe('25 %');expect(share(1,500)).toBe('меньше 1 %');expect(share(0,100)).toBe('—');expect(share(5,0)).toBe('—');
 });
 it('says template deadlines in days',()=>{
  expect(term(1440)).toBe('1 день');expect(term(2880)).toBe('2 дня');expect(term(4320)).toBe('3 дня');expect(term(7200)).toBe('5 дней');expect(term(30)).toBe('1 день');
  expect(term(11*1440)).toBe('11 дней');expect(term(21*1440)).toBe('21 день');
 });
});
