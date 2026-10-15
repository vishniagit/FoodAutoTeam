import {describe,expect,it} from 'vitest';
import {link,period,plan} from '../features/products/QualityDocs';

describe('quality documents',()=>{
 it('accepts only https links',()=>{
  expect(link('https://disk.example/d.pdf')).toBe('');
  expect(link('http://disk.example/d.pdf')).toBe('Нужна ссылка https://');
  expect(link('декларация.pdf')).toBe('Вставьте ссылку на файл документа');
 });
 it('offers a year from today',()=>{
  expect(period('2026-10-15')).toEqual({from:'2026-10-15',until:'2027-10-14'});
  expect(period('2028-02-29')).toEqual({from:'2028-02-29',until:'2029-02-28'});
 });
 it('says who gets reminders',()=>{
  expect(plan({enabled:true,routes:{'60':'product_manager','30':'product_manager','7':'head','0':'head'}})).toBe('Задача придёт за 60 дней — продакт-менеджеру, за 30 дней — продакт-менеджеру, за 7 дней — руководителю, в день окончания — руководителю.');
  expect(plan({enabled:false,routes:{}})).toContain('выключены');
 });
});
