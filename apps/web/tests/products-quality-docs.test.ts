import {describe,expect,it} from 'vitest';
import {link,period} from '../features/products/QualityDocs';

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
});
