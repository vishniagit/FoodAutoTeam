import {describe,expect,it} from 'vitest';
import {parse,reference,shown} from '../features/products/Attributes';

describe('handling notes',()=>{
 it('checks values by field type',()=>{
  expect(parse({type:'integer',min:1,max:100},' 12 ')).toEqual({value:12});
  expect(parse({type:'integer',min:1,max:100},'0').error).toBe('Число от 1 до 100');
  expect(parse({type:'integer',min:0,max:365},'2,5').error).toBe('Нужно целое число');
  expect(parse({type:'boolean',min:null,max:null},'yes')).toEqual({value:true});
  expect(parse({type:'text',min:null,max:null},'ок').error).toBe('Хотя бы 3 символа');
 });
 it('asks for a plain source',()=>{
  expect(reference('Письмо поставщика от 10.10')).toBe('');
  expect(reference('https://x.ru/doc')).toContain('Без ссылок');
  expect(reference('ab')).toContain('хотя бы 3');
 });
 it('shows values in words',()=>{
  expect(shown({type:'boolean'},true)).toBe('да');
  expect(shown({type:'integer'},40)).toBe('40');
 });
});
