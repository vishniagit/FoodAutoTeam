import {describe,expect,it} from 'vitest';
import {monthRows,running,type Month} from '../features/sales/Month';
import {choose,story,unseen,type Move} from '../features/sales/PriceEffect';
import {hurt,type Item} from '../features/sales/Abc';

const sums={so_far:'14000',same_days:'14000',previous_month:'30000',daily_rate:'1000',forecast:'31000',vs_same_days:0,vs_previous_month:3.3};
const month:Month={month:'октябрь',year:2026,since:'2026-10-01',until:'2026-10-14',end:'2026-10-31',days:31,elapsed:14,previous:{month:'сентябрь',since:'2026-09-01',until:'2026-09-30',same_until:'2026-09-14'},complete:true,rate_days:14,pattern_weeks:8,
 total:sums,channels:[{provider:'wb',name:'Wildberries',...sums}],by_day:[{day:'2026-10-01',actual:'100',previous:'50'},{day:'2026-10-02',actual:'200',previous:'50'},{day:'2026-10-03',actual:null,previous:'50'},{day:'2026-10-04',actual:null,previous:null}],down:[],up:[]};
const move=(x:Partial<Move>):Move=>({id:'a',code:'1',name:'Батончики',photo_url:null,provider:'ozon',channel:'Ozon',week:'2026-09-03',week_end:'2026-09-09',price_before:'1281',price_after:'1350',price_change:5.4,buyer_before:'936',buyer_after:'1026',buyer_change:9.6,
 units_before:'28',units_after:'11',units_change:-60.7,revenue_before:'35868',revenue_after:'14850',revenue_change:-58.6,market_change:-35.3,versus_market:-36,verdict:'worse',...x});
const item=(x:Partial<Item>):Item=>({id:'a',code:'1',name:'Батончики',photo_url:null,linked:true,grade:'A',share:'5',cumulative:'5',revenue:'1',previous_revenue:'1',units:1,channels:{},previous_grade:'A',stock:[],xyz:'X',variation:1,...x});

describe('month forecast',()=>{
 it('adds up this month and the previous one day by day',()=>{
  expect(running(month.by_day)).toEqual([{day:1,actual:100,previous:50},{day:2,actual:300,previous:100},{day:3,actual:null,previous:150},{day:4,actual:null,previous:null}]);
 });
 it('exports marketplaces and the total',()=>{
  const rows=monthRows(month);
  expect(rows).toHaveLength(3);
  expect(rows[0][1]).toBe('С начала месяца по 2026-10-14, ₽');
  expect(rows[2]).toEqual(['Всего','14000','14000','0','1000','31000','30000','3,3']);
 });
});

describe('price rises buyers saw',()=>{
 it('tells when the buyer barely noticed',()=>{
  expect(unseen({price_change:5.8,buyer_change:-2})).toBe(false);
  expect(unseen({price_change:5.8,buyer_change:-1.3})).toBe(true);
  expect(unseen({price_change:5.8,buyer_change:null})).toBe(false);
  expect(story(move({buyer_change:-1.3}))).toContain('Покупатель изменения почти не заметил: цена для него сдвинулась на −1,3 %.');
 });
 it('searches by name or code',()=>{
  expect(choose([move({}),move({id:'b',name:'Бульон',code:'77'})],'','','бульон').map(m=>m.id)).toEqual(['b']);
  expect(choose([move({}),move({id:'b',name:'Бульон',code:'77'})],'','','77').map(m=>m.id)).toEqual(['b']);
 });
 it('finds leaders hurt by a rise, once per product and marketplace',()=>{
  const items=[item({}),item({id:'c',grade:'B'})];
  const moves=[move({}),move({week:'2026-08-20'}),move({id:'c'}),move({id:'a',provider:'wb',channel:'Wildberries',buyer_change:0.5}),move({id:'a',provider:'wb',channel:'Wildberries',verdict:'better'})];
  expect(hurt(items,moves).map(m=>m.id+m.provider+m.week)).toEqual(['aozon2026-09-03']);
 });
});
