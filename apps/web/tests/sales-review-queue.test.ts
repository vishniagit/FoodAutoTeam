import {describe,expect,it} from 'vitest';
import {after,fill,pick,variants} from '../features/sales/ReviewQueue';

describe('review answer queue',()=>{
 it('splits template variants',()=>{
  expect(variants('Первый\n---\nВторой\n ---  \nТретий')).toEqual(['Первый','Второй','Третий']);
  expect(variants('Один')).toEqual(['Один']);
 });
 it('fills the product like the server does',()=>{
  expect(fill('Спасибо за {товар}! {товар}',' Мюсли ')).toBe('Спасибо за Мюсли! Мюсли');
  expect(fill('Про {товар}','Очень длинное название батончика с орехами и мёдом 40 г')).toBe('Про товар');
 });
 it('filters reviews',()=>{
  const r={rating:5,safety_flag:false,draft:null,text:' Без текста '};
  expect(pick(r,'quick')).toBe(true);
  expect(pick({...r,text:'Вкусно'},'quick')).toBe(false);
  expect(pick({...r,rating:2},'negative')).toBe(true);
  expect(pick({...r,draft:'Спасибо'},'drafts')).toBe(true);
  expect(pick(r,'safety')).toBe(false);
 });
 it('moves to the next review',()=>{
  expect(after(['a','b','c'],'a')).toBe('b');
  expect(after(['a','b','c'],'c')).toBe('b');
  expect(after(['a'],'a')).toBe(null);
  expect(after(['a','b'],'x')).toBe('a');
 });
});
