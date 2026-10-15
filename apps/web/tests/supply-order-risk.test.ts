import {describe,expect,it} from 'vitest';
import {risk} from '../features/supply/Orders';

const cover=(days:string|null,units:number|null,reason:string|null=null)=>({days_stock:days,units_30:units,reason,note:null});
describe('delivery delay risk',()=>{
 it('says stock lasts past the new date',()=>{
  const r=risk(cover('40',30),'2030-03-01','2030-03-10','2030-03-20');
  expect(r.tone).toBe('ok');expect(r.text).toContain('хватит примерно до 10 апреля 2030');
 });
 it('counts days and sales lost when stock runs out between the dates',()=>{
  const r=risk(cover('12.4',60),'2030-03-01','2030-03-10','2030-03-20');
  expect(r.tone).toBe('bad');expect(r.text).toBe('Товар закончится примерно 13 марта 2030 г.: до новой даты 7 дн. без товара — около 14 шт. продаж.');
 });
 it('counts only the added days when stock runs out before the old date',()=>{
  expect(risk(cover('3',30),'2030-03-01','2030-03-10','2030-03-15').text).toContain('ещё до прежней даты; перенос добавит 5 дн. без товара — около 5 шт. продаж');
 });
 it('says why it cannot judge',()=>{
  expect(risk(cover(null,null,'Нет продаж за 30 дней'),'2030-03-01','2030-03-10','2030-03-15').text).toBe('Оценить нехватку не получилось: нет продаж за 30 дней.');
 });
});
