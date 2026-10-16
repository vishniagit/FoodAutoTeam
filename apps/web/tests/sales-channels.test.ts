import {describe,expect,it} from 'vitest';
import {channelNote,channelRows,sideLine,times,type ChannelItem,type Channels,type Side} from '../features/sales/Channels';
import {focus} from '../features/products/ProductFocus';
import {digest} from '../features/sales/Focus';

const side=(x:Partial<Side>):Side=>({provider:'wb',name:'WB',card:true,units:93,revenue:'93000',price:'1000',buyer_price:'891',stock:90,out:false,...x});
const item=(x:Partial<ChannelItem>):ChannelItem=>({id:'p',code:'1',name:'Батончики',photo_url:null,status:'weaker',lead:'wb',lag:'ozon',ratio:2,gap_units:47,gap_revenue:'62040',dearer:null,
 channels:[side({}),side({provider:'ozon',name:'Ozon',units:46,price:'1320',buyer_price:'887',stock:32})],...x});
const nocard=item({id:'c',name:'Печенье',status:'no_card',ratio:null,gap_units:113,gap_revenue:'95937',channels:[side({units:113}),side({provider:'ozon',name:'Ozon',card:false,units:0,price:null,buyer_price:null,stock:null,out:true})]});
const channels=(items:ChannelItem[]):Channels=>({connected:true,since:'2026-09-14',until:'2026-10-11',weeks:4,min_units:8,ratio:2,dearer:10,providers:[{key:'wb',name:'WB'},{key:'ozon',name:'Ozon'}],
 statuses:[{key:'no_card',name:'Нет карточки',count:1},{key:'no_stock',name:'Нет запаса',count:0},{key:'weaker',name:'Продаётся хуже',count:1},{key:'even',name:'Ровно',count:1},{key:'few',name:'Мало продаж',count:0}],gap_revenue:'157977',items});
const names={no_card:'Нет карточки',no_stock:'Нет запаса',weaker:'Продаётся хуже',even:'Ровно',few:'Мало продаж'};

describe('WB against Ozon',()=>{
 it('says where the product lags and what to check',()=>{
  expect(channelNote(nocard)).toBe('Нет карточки на Ozon — на WB 113 шт. за 4 недели');
  expect(channelNote(item({}))).toBe('На Ozon продаж в 2 раза меньше');
  expect(channelNote(item({dearer:13,ratio:2.6}))).toBe('На Ozon продаж в 2,6 раза меньше — покупатель платит там на 13 % больше');
  expect(channelNote(item({status:'no_stock'}))).toBe('На складах Ozon нет запаса — на WB 93 шт., на Ozon 46');
  expect(channelNote(item({status:'even'}))).toBe('');
  expect([times(2),times(2.6),times(5),times(4.96),times(22)]).toEqual(['2\u00a0раза','2,6\u00a0раза','5\u00a0раз','5\u00a0раз','22\u00a0раза']);
  expect(sideLine(side({stock:0}))).toMatch(/со своего склада$/);expect(sideLine(side({stock:0,out:true}))).toMatch(/запас 0$/);
  expect(sideLine(side({}))).toMatch(/^93 шт\. · 891\s₽ · запас 90$/);expect(sideLine(nocard.channels[1])).toBe('нет карточки');
 });
 it('exports each marketplace side by side',()=>{
  const rows=channelRows([nocard],[{key:'wb',name:'WB'},{key:'ozon',name:'Ozon'}],names);
  expect(rows[0]).toEqual(['Артикул','Товар','Сравнение','WB, шт.','WB, цена для покупателя','WB, запас на складах','Ozon, шт.','Ozon, цена для покупателя','Ozon, запас на складах','Разрыв, шт.','Разрыв, ₽','Что проверить']);
  expect(rows[1].slice(2,10)).toEqual(['Нет карточки','113','891','90','нет карточки','','','113']);
 });
 it('feeds the week digest and the product focus',()=>{
  const card=digest({channels:channels([nocard,item({}),item({id:'e',status:'even',gap_units:0,gap_revenue:'0'})])}).find(c=>c.key==='channels')!;
  expect(card.value).toBe('2 товара');expect(card.tone).toBe('bad');expect(card.note).toContain('без карточки на второй площадке — 1');
  expect(card.lines.map(l=>l.note)).toEqual(['нет карточки на Ozon — на WB 113 шт. за 4 недели','на Ozon продаж в 2 раза меньше']);
  expect(digest({channels:channels([item({status:'even'})])}).find(c=>c.key==='channels')).toBeUndefined();
  expect(focus('c',{channel:nocard})[0]).toMatchObject({key:'channels',tone:'warning',title:'Нет карточки на Ozon'});
  expect(focus('p',{channel:item({})})[0]).toMatchObject({tone:'info',title:'На Ozon продаётся хуже'});
  expect(focus('p',{channel:item({status:'even'})}).find(p=>p.key==='channels')).toBeUndefined();
 });
});
