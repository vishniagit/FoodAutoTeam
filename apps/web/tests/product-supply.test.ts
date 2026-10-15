import {describe,expect,it} from 'vitest';
import {blocked,explain} from '../features/products/ProductSupply';

describe('product supply',()=>{
 it('explains the recommendation',()=>{
  const text=explain({forecast:{daily:'3.25',reliable:true,observed_days:40},available_stock:20,in_transit:30,history_days:60,excluded_stockout_days:5,
   parameters:{lead_days:14,safety_days:7,shelf_life_days:180,moq:50,pack_size:10},recommendation:{quantity:20,blocked:false,reason:''}});
  expect(text).toContain('Продаётся около 3,3 шт. в день — по 40 дн.');expect(text).toContain('в пути 30 шт.');expect(text).toContain('страховой запас на 7 дн.');expect(text).toContain('минимум 50 шт., кратно 10');
 });
 it('says plainly what blocks it',()=>{
  expect(blocked('Заполните срок годности и страховой запас в настройках SKU')).toContain('не заданы страховой запас');
  expect(blocked('Нужно не менее 14 наблюдаемых дней без дефицита; ручная правка не заменяет историю')).toContain('Мало истории продаж');
  expect(blocked('Поставщик заблокирован')).toContain('назначьте другого');
 });
});
