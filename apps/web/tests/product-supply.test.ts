import {describe,expect,it} from 'vitest';
import {explain} from '../features/products/ProductSupply';

describe('product supply',()=>{
 it('explains the recommendation like the order list counts it',()=>{
  const text=explain({stock:40,days_stock:'12.5',quantity:60,reason:null,note:null,supplier_id:'s',supplier_name:'Сады',lead_days:14,moq:50,pack_size:10,enough:false,units_30:96,target_days:21,primary_outdated:false});
  expect(text).toBe('За 30 дней продано 96 шт.; на площадках 40 шт. — хватит примерно на 12,5 дн.; держим запас на 21 дн. плюс 14 дн. на поставку; минимум 50 шт., кратно 10.');
 });
 it('leaves out what is unknown',()=>{
  expect(explain({stock:null,days_stock:null,quantity:null,reason:'Нет продаж',note:null,supplier_id:null,supplier_name:null,lead_days:0,moq:1,pack_size:1,enough:false,units_30:null,target_days:21,primary_outdated:false}))
   .toBe('Держим запас на 21 дн.; срок поставки неизвестен — нет основного поставщика.');
 });
});
