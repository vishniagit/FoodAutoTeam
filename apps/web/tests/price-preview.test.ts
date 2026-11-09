import {describe,expect,it} from 'vitest';
import {calc,priceIndex,type Channel} from '../features/sales/PricePreview';
const base:Channel={provider:'ozon',name:'Ozon',current_price:'1000',seller_price:'980',buyer_price:'600',payout:'470',units_week:10,realised:'0.98',keep:'0.6',fixed:'118',buyer_ratio:'0.6122',commission_percent:40,actions:[]};
describe('price preview',()=>{
 it('reproduces the current payout and moves it with the price',()=>{
  expect(Math.round(calc(base,1000).payout!)).toBe(470);
  expect(Math.round(calc(base,900).payout!)).toBe(411);
  expect(calc(base,1000).profit).toBeNull();
 });
 it('subtracts cost for profit',()=>{
  expect(Math.round(calc({...base,cost:'300'},1000).profit!)).toBe(170);
 });
 it('keeps missing financial coefficients unknown',()=>{
  expect(calc({...base,keep:null,fixed:null,cost:'300',complete:false},1000)).toMatchObject({payout:null,profit:null});
 });
 it('does not turn an unknown WB comparison price into a zero index',()=>{
  const index={value:1.1,color:'RED',label:null,external_price:'1000',external_source:'own',wb_price:null};
  expect(priceIndex({...base,index},900,{...base,provider:'wb',current_price:null},0)).toBeCloseTo(.99);
  expect(priceIndex({...base,current_price:null,index},900)).toBeNull();
 });
 it('accounts for a changed WB price only when its comparison basis is known',()=>{
  const index={value:1.1,color:'RED',label:null,external_price:'1000',external_source:'own',wb_price:'1000'};
  expect(priceIndex({...base,index},900,{...base,provider:'wb'},1100)).toBeCloseTo(.9);
 });
});
