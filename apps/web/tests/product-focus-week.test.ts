import {describe,expect,it} from 'vitest';
import {focus} from '../features/products/ProductFocus';
import {digest} from '../features/sales/Focus';
import type {Item} from '../features/sales/Abc';
import type {StuckItem} from '../features/supply/Stuck';
import type {WbCard,WbStock} from '../features/supply/WbStock';
import type {Move} from '../features/sales/PriceEffect';
import type {FunnelItem} from '../features/sales/Funnel';

const item=(x:Partial<Item>):Item=>({id:'p',code:'1',name:'Сгущенка',photo_url:null,linked:true,grade:'A',share:'12.5',cumulative:'12.5',revenue:'1',previous_revenue:'1',units:1,channels:{},previous_grade:'A',stock:[],xyz:'X',variation:10,...x});
const stuck:StuckItem={id:'p',code:'1',name:'Сгущенка',photo_url:null,units:30,kinds:{expiring:30},kind:'expiring',available:0,markable:false,price:null,value:null,warehouses:[]};
const card=(x:Partial<WbCard>):WbCard=>({id:'p',code:'1',name:'Сгущенка',photo_url:null,nm_id:'9',article:null,unit_factor:1,stock:635,returning:0,to_buyers:0,availability:'nonLiquid',availability_label:'неликвид',sold_wb:2,sold_own:443,own_share:100,daily:'15',daily_wb:'0.07',cover_days:null,ship:0,status:'stuck',price:null,value:null,ready_hours:null,...x});
const move=(x:Partial<Move>):Move=>({id:'p',code:'1',name:'Сгущенка',photo_url:null,provider:'ozon',channel:'Ozon',week:'2026-09-03',week_end:'2026-09-09',price_before:'100',price_after:'110',price_change:10,buyer_before:'80',buyer_after:'88',buyer_change:10,units_before:'10',units_after:'5',units_change:-50,revenue_before:'1000',revenue_after:'550',revenue_change:-45,market_change:-10,versus_market:-38.9,verdict:'worse',...x});
const step={openCount:100,cartCount:10,orderCount:4,orderSum:4000,buyoutCount:4,to_cart:10,to_order:40};
const funnel:FunnelItem={id:'p',code:'1',name:'Сгущенка',photo_url:null,rating:null,now:step,before:step,flags:['delivery'],causes:[]};

describe('what matters about a product',()=>{
 it('lists pressing points first and links each to its screen',()=>{
  const points=focus('p',{abc:item({stock:[{provider:'ozon',out:true,days:null}]}),stuck,wb:[card({})],moves:[move({})],funnel});
  expect(points.map(p=>p.key)).toEqual(['leader','stuck','wb9','price','funneldelivery']);
  expect(points[0].text).toBe('12,5 % выручки за 90 дней · нет на складах Ozon.');
  expect(points[1].href).toBe('/products/p/stock');expect(points[1].text).toBe('Истекает срок годности — 30 шт.');
  expect(focus('p',{stuck:{...stuck,units:3,kinds:{other:3}}})).toEqual([]);
  expect(points[3].title).toBe('Подорожание на Ozon не окупилось');
 });
 it('skips a rise the buyer did not see and says when nothing is wrong',()=>{
  expect(focus('p',{abc:item({}),moves:[move({buyer_change:0.5})]}).map(p=>p.key)).toEqual(['grade']);
  expect(focus('p',{abc:item({})})[0].text).toBe('12,5 % выручки за 90 дней, спрос ровный. Явных проблем в продажах и запасе нет.');
  expect(focus('p',{})).toEqual([]);
 });
});

describe('main points of the week',()=>{
 it('makes a card per loaded report',()=>{
  const wb:WbStock={connected:true,loaded:true,updated_at:null,until:'2026-10-14',window:28,days:28,choices:[14,28,42],stuck_days:90,minimum:5,
   totals:{stock:635,sold_wb:2,sold_own:443,stuck:1,stuck_units:635,stuck_value:'920469',ship:0,ship_units:0},unlinked:0,items:[card({})]};
  const cards=digest({abc:{items:[item({stock:[{provider:'wb',out:false,days:3}]}),item({id:'q',grade:'B'})]},wb});
  expect(cards.map(c=>c.key)).toEqual(['leaders','wb']);
  expect(cards[0].value).toBe('1');expect(cards[0].lines[0].note).toBe('WB: на 3 дн.');
  expect(cards[1].value).toBe('635 шт.');expect(cards[1].note).toContain('1 карточка');expect(cards[1].tone).toBe('bad');
  expect(digest({})).toEqual([]);
 });
});
