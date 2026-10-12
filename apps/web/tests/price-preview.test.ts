import {describe,expect,it} from 'vitest';
import {calc,type Channel} from '../features/sales/PricePreview';
const base:Channel={provider:'ozon',name:'Ozon',current_price:'1000',seller_price:'980',buyer_price:'600',payout:'470',units_week:10,realised:'0.98',keep:'0.6',fixed:'118',buyer_ratio:'0.6122',commission_percent:40,actions:[]};
describe('price preview',()=>{
 it('reproduces the current payout and moves it with the price',()=>{
  expect(Math.round(calc(base,1000).payout)).toBe(470);
  expect(Math.round(calc(base,900).payout)).toBe(411);
  expect(calc(base,1000).profit).toBeNull();
 });
 it('subtracts cost for profit',()=>{
  expect(Math.round(calc({...base,cost:'300'},1000).profit!)).toBe(170);
 });
});
