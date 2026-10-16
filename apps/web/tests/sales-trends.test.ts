import {describe,expect,it} from 'vitest';
import {signed,stockLine,trendNote,trendRows,type TrendChannel,type TrendItem,type Trends} from '../features/sales/Trends';
import {focus} from '../features/products/ProductFocus';
import {digest} from '../features/sales/Focus';

const ch=(x:Partial<TrendChannel>):TrendChannel=>({provider:'ozon',name:'Ozon',before:20,after:48,change:140,status:'up',stock:10,days:11,out:false,...x});
const item=(x:Partial<TrendItem>):TrendItem=>({id:'p',code:'1',name:'Бульон',photo_url:null,status:'up',units:[5,5,5,5,12,12,12,12],before:20,after:48,change:140,revenue_before:'20000',revenue_after:'48000',channels:[ch({})],short:true,out_of_stock:false,...x});
const stopped=item({id:'s',name:'Хлебцы',status:'stopped',before:12,after:0,change:-100,short:false,out_of_stock:true,channels:[ch({before:12,after:0,change:-100,status:'stopped',stock:0,days:null,out:true}),ch({provider:'wb',name:'WB',before:0,after:0,change:null,status:'few',stock:77,days:null})]});
const trends=(items:TrendItem[]):Trends=>({since:'2026-08-17',until:'2026-10-11',weeks:[],half:4,step:30,min_units:20,short_days:21,
 statuses:[{key:'stopped',name:'Перестал продаваться',count:1},{key:'down',name:'Падает',count:0},{key:'up',name:'Растёт',count:1},{key:'new',name:'Новый',count:0},{key:'steady',name:'Ровно',count:0},{key:'few',name:'Мало продаж',count:0}],short:1,items});

describe('sales trends',()=>{
 it('says the change, stock and what to check',()=>{
  expect(signed(140)).toBe('+140\u00a0%');expect(signed(-53)).toBe('−53\u00a0%');expect(signed(null)).toBe('новый');
  expect(stockLine(stopped)).toBe('Ozon 0 шт. · WB 77 шт.');expect(stockLine(item({channels:[ch({stock:null})]}))).toBe('—');
  expect(trendNote(stopped)).toBe('Закончился на складах Ozon — продажи оттуда остановились');
  expect(trendNote(item({}))).toBe('Ozon: запаса на складах хватит на 11 дн. при новом темпе');
  expect(trendNote(item({short:false}))).toBe('');
  expect(trendNote(item({channels:[ch({stock:1,days:0})]}))).toBe('Ozon: на складах 1 шт. — меньше чем на день при новом темпе');
  expect(trendNote(item({status:'stopped',short:false}))).toContain('Запас на складах площадок есть');
 });
 it('exports rows',()=>{
  expect(trendRows([item({})],['2026-08-17','2026-08-24','2026-08-31','2026-09-07','2026-09-14','2026-09-21','2026-09-28','2026-10-05'],{up:'Растёт'})[1])
   .toEqual(['1','Бульон','Растёт','5','5','5','5','12','12','12','12','20','48','140','Ozon 10 шт.','Ozon: запаса на складах хватит на 11 дн. при новом темпе']);
 });
 it('feeds the week page and the product',()=>{
  const card=digest({trends:trends([item({}),stopped])})[0];
  expect(card.key).toBe('trends');expect(card.value).toBe('1 ↑ · 1 ↓');expect(card.tone).toBe('bad');
  expect(card.lines.map(l=>l.id)).toEqual(['s','p']);expect(card.lines[0].note).toBe('перестал продаваться · закончился на складах Ozon — продажи оттуда остановились');
  expect(focus('s',{trend:stopped}).map(p=>[p.key,p.tone,p.title])).toEqual([['trend','error','Перестал продаваться']]);
  expect(focus('p',{trend:item({})})[0].title).toBe('Растёт быстрее запаса');
  expect(focus('p',{trend:item({short:false})})[0].tone).toBe('success');
  expect(focus('p',{trend:item({status:'down',change:-40,before:50,after:30,short:false})})[0].text).toBe('−40\u00a0% за 4 недели к 4 предыдущим: 50 → 30 шт.');
 });
});
