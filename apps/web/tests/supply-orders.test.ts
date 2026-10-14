import {describe,expect,it} from 'vitest';
import {fits,roundUp,share} from '../features/supply/Orders';

describe('supplier orders',()=>{
 const s={moq:100,pack_size:24};
 it('explains why a quantity cannot be ordered',()=>{
  expect(fits(0,s)).toBe('Укажите количество');
  expect(fits(48,s)).toBe('Минимальный заказ 100 шт.');
  expect(fits(110,s)).toBe('Кратно упаковке по 24 шт.');
  expect(fits(120,s)).toBe('');
 });
 it('rounds up to the minimum order in whole packs',()=>{
  expect(roundUp(1,s)).toBe(120);
  expect(roundUp(121,s)).toBe(144);
  expect(roundUp(144,s)).toBe(144);
  expect(roundUp(5,{moq:1,pack_size:1})).toBe(5);
 });
 it('shows the accepted share',()=>{
  expect(share({quantity:200,accepted:50})).toBe(25);
  expect(share({quantity:0,accepted:0})).toBe(0);
  expect(share({quantity:10,accepted:12})).toBe(100);
 });
});
