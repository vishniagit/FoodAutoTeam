import {describe,expect,it} from 'vitest';
import {cover,wbRows,type WbCard} from '../features/supply/WbStock';

const card=(x:Partial<WbCard>):WbCard=>({id:'1',code:'120100',name:'Сгущенка',photo_url:null,nm_id:'985393681',article:'120100',unit_factor:1,stock:635,returning:4,to_buyers:3,availability:'nonLiquid',availability_label:'неликвид',
 sold_wb:2,sold_own:443,own_share:100,daily:'15.89',daily_wb:'0.07',cover_days:'8890',ship:0,status:'stuck',price:'1450',value:'920469',ready_hours:63,...x});

describe('WB warehouse stock',()=>{
 it('says how long the stock lasts at the rate it sells from WB',()=>{
  expect(cover(card({}))).toBe('больше чем на год');
  expect(cover(card({cover_days:'45'}))).toBe('на 45 дн.');
  expect(cover(card({cover_days:null}))).toBe('со складов WB не продавался');
  expect(cover(card({stock:0,cover_days:null}))).toBe('нет на складах WB');
 });
 it('exports one row per card',()=>{
  const rows=wbRows([card({}),card({nm_id:'2',status:'ship',stock:0,cover_days:null,ship:28,value:null,availability_label:null})]);
  expect(rows).toHaveLength(3);
  expect(rows[1]).toEqual(['120100','Сгущенка','985393681','Лежит и не продаётся','635','4','2','443','больше чем на год','0','неликвид','920469']);
  expect(rows[2][3]).toBe('Можно довезти');expect(rows[2][9]).toBe('28');
 });
});
