import {describe,expect,it} from 'vitest';
import {choose,effectRows,signed,story,type Move} from '../features/sales/PriceEffect';
import {ready,pick,type FunnelItem,type Step} from '../features/sales/Funnel';

const move=(x:Partial<Move>):Move=>({id:'1',code:'120100',name:'Бульон',photo_url:null,provider:'ozon',channel:'Ozon',week:'2026-08-27',week_end:'2026-09-02',price_before:'1218',price_after:'1291',price_change:6,
 units_before:'28.5',units_after:'16.0',units_change:-43.9,revenue_before:'34713',revenue_after:'20656',revenue_change:-39.7,market_change:-21.7,versus_market:-23,verdict:'worse',...x});

describe('price and sales',()=>{
 it('writes signed percents in Russian',()=>{
  expect(signed(5.8)).toBe('+5,8 %');expect(signed(-12)).toBe('−12 %');expect(signed(0)).toBe('0 %');expect(signed(null)).toBe('—');
 });
 it('tells what happened in one sentence',()=>{
  expect(story(move({}))).toBe('Цену подняли на 6 %: продажи −43,9 %, выручка −39,7 % при −21,7 % у площадки.');
  expect(story(move({price_change:-7.4,verdict:'early',units_change:null}))).toBe('Цену снизили на 7,4 %: прошла только неделя после изменения, судить рано.');
 });
 it('filters by direction and verdict and exports',()=>{
  const items=[move({id:'a'}),move({id:'b',price_change:-5,verdict:'better'}),move({id:'c',verdict:'early'})];
  expect(choose(items,'up','').map(m=>m.id)).toEqual(['a','c']);
  expect(choose(items,'down','').map(m=>m.id)).toEqual(['b']);
  expect(choose(items,'','better').map(m=>m.id)).toEqual(['b']);
  const rows=effectRows([items[0]]);
  expect(rows[0]).toHaveLength(19);
  expect(rows[1]).toEqual(['120100','Бульон','Ozon','2026-08-27','1218','1291','6','','','28,5','16,0','-43,9','34713','20656','-39,7','-21,7','Выручка хуже площадки','',story(items[0])]);
 });
});

describe('WB delivery time',()=>{
 it('says hours as days and hours',()=>{
  expect(ready(58)).toBe('2 дн. 10 ч');expect(ready(48)).toBe('2 дн.');expect(ready(5)).toBe('5 ч');expect(ready(0)).toBe('—');expect(ready(undefined)).toBe('—');
 });
 it('filters long delivery',()=>{
  const step:Step={openCount:100,cartCount:10,orderCount:4,orderSum:4000,buyoutCount:4,to_cart:10,to_order:40};
  const card=(id:string,flags:FunnelItem['flags']):FunnelItem=>({id,code:id,name:id,photo_url:null,rating:null,now:step,before:step,flags,causes:[]});
  expect(pick([card('a',['delivery']),card('b',['order'])],'delivery').map(i=>i.id)).toEqual(['a']);
 });
});
