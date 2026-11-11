import {describe,expect,it} from 'vitest';
import {lasts,part,turnRows,type Band,type TurnItem,type Turnover} from '../features/supply/Turnover';
import {focus} from '../features/products/ProductFocus';
import {digest} from '../features/sales/Focus';

const item=(x:Partial<TurnItem>):TurnItem=>({id:'p',code:'1',name:'Сгущенка',photo_url:null,provider:'ozon',available:90,daily:'1.00',daily_own:'0.00',days:90,band:'slow',price:'1000',value:'90000',...x});
const names:Record<Band,string>={unknown:'Нужна проверка комплектации',fast:'До 30 дней',normal:'31–60 дней',slow:'61–120 дней',stuck:'Больше 120 дней или не продаётся'};
const band=(b:Band,value:string,units=10)=>({band:b,name:names[b],units,products:1,value,channels:{wb:{units:0,products:0,value:'0'},ozon:{units,products:1,value}}});

describe('stock turnover',()=>{
 it('says how long stock lasts and shares',()=>{
  expect(lasts(item({}))).toBe('на 90 дн.');expect(lasts(item({days:400}))).toBe('больше года');expect(lasts(item({days:null}))).toBe('не продаётся');expect(lasts(item({days:null,quantity_complete:false}))).toBe('не подтверждено');
  expect(part('25','100')).toBe('25 %');expect(part(null,'100')).toBe('—');expect(part('5','0')).toBe('0 %');
 });
 it('exports rows',()=>{
  expect(turnRows([item({})],names)[1]).toEqual(['1','Сгущенка','Ozon','90','1,00','90','61–120 дней','1000','90000']);
 });
 it('feeds the week page and the product',()=>{
  const t:Turnover={sources:[],missing:[],price_days:28,value_known:true,units:30,value:'300',bands:[band('fast','100'),band('slow','150'),band('stuck','50')],items:[item({})]};
  const card=digest({turnover:t})[0];
  expect(card.key).toBe('turnover');expect(card.note.startsWith('67 %')).toBe(true);expect(card.tone).toBe('bad');expect(card.lines[0].note).toBe('Ozon: 90 шт., на 90 дн.');
  expect(focus('p',{ozon:item({})}).map(p=>p.key)).toEqual(['ozon-slow']);
  expect(focus('p',{ozon:item({band:'fast',days:10})})).toEqual([]);
 });
});
