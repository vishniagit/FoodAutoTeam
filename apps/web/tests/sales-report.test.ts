import {describe,expect,it} from 'vitest';
import {arrange,invalid,presets,returnsShare} from '../features/sales/SalesReport';

const row=(name:string,sold:number,back:number,net:number)=>({sku:name,article:'A-'+name,name,sales_quantity:sold,returns_quantity:back,sales_amount:'0',returns_amount:'0',net_quantity:sold-back,net_amount:String(net)});
describe('sales report',()=>{
 it('offers periods ending yesterday and last month',()=>{
  const p=presets('2026-10-15');
  expect(p[0]).toMatchObject({label:'Вчера',since:'2026-10-14',until:'2026-10-14'});
  expect(p[1]).toMatchObject({since:'2026-10-08',until:'2026-10-14'});
  expect(p[3]).toMatchObject({label:'Сентябрь',since:'2026-09-01',until:'2026-09-30'});
  expect(presets('2026-01-10')[3]).toMatchObject({since:'2025-12-01',until:'2025-12-31'});
 });
 it('checks the period',()=>{
  expect(invalid('2026-10-01','2026-10-31','2026-11-01')).toBe('');
  expect(invalid('2026-10-01','2026-11-01','2026-11-05')).toBe('Не больше 31 дня');
  expect(invalid('2026-10-05','2026-10-01','2026-11-05')).toBe('Начало позже конца');
  expect(invalid('2026-10-05','2026-10-20','2026-10-10')).toBe('Конец периода в будущем');
 });
 it('counts returns and sorts products',()=>{
  expect(returnsShare({sales_quantity:40,returns_quantity:6})).toBe(15);
  expect(returnsShare({sales_quantity:0,returns_quantity:1})).toBe(null);
  const rows=[row('Мюсли',10,1,500),row('Гранола',30,9,900),row('Хлебцы',5,0,100)];
  expect(arrange(rows,'','net_amount').map(r=>r.name)).toEqual(['Гранола','Мюсли','Хлебцы']);
  expect(arrange(rows,'','returns_share').map(r=>r.name)).toEqual(['Гранола','Мюсли','Хлебцы']);
  expect(arrange(rows,'','name').map(r=>r.name)).toEqual(['Гранола','Мюсли','Хлебцы']);
  expect(arrange(rows,'a-хле','net_amount').map(r=>r.name)).toEqual(['Хлебцы']);
 });
});
