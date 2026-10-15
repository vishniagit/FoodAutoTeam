import {describe,expect,it} from 'vitest';
import {kindsNote,place,stuckRows,type StuckItem} from '../features/supply/Stuck';
import {funnelRows,pct,pick,points,span,type FunnelItem,type Step} from '../features/sales/Funnel';

const stuck:StuckItem={id:'1',code:'120100',name:'Лимонад',photo_url:null,units:33,kinds:{return:3,expiring:30},kind:'expiring',available:0,markable:true,price:'1000',value:'33000',
 warehouses:[{name:'ДОМОДЕДОВО_РФЦ',kind:'expiring',units:30},{name:'ГРИВНО_РФЦ',kind:'return',units:3}]};
const step=(o:number,c:number,n:number):Step=>({openCount:o,cartCount:c,orderCount:n,orderSum:n*1000,buyoutCount:n,to_cart:o?Math.round(c*1000/o)/10:null,to_order:c?Math.round(n*1000/c)/10:null});
const card=(x:Partial<FunnelItem>):FunnelItem=>({id:'1',code:'1',name:'Зефир',photo_url:null,rating:4.5,now:step(100,10,4),before:step(100,10,4),flags:[],causes:[],...x});

describe('Ozon problem stock',()=>{
 it('names kinds most urgent first and warehouses for people',()=>{
  expect(kindsNote(stuck.kinds)).toBe('истекает срок годности — 30 шт., ждёт вывоза — 3 шт.');
  expect(place('НОВОСИБИРСК_РФЦ_НОВЫЙ')).toBe('НОВОСИБИРСК РФЦ НОВЫЙ');
 });
 it('exports one row per product and warehouse',()=>{
  const rows=stuckRows([stuck]);
  expect(rows).toHaveLength(3);
  expect(rows[1]).toEqual(['120100','Лимонад','ДОМОДЕДОВО РФЦ','Истекает срок годности','30','0','1000','да']);
  expect(rows[2][3]).toBe('Ждёт вывоза');
 });
});

describe('WB funnel',()=>{
 it('writes conversions and their change in Russian',()=>{
  expect(pct(12.5)).toBe('12,5 %');expect(pct(null)).toBe('—');
  expect(points(12.5,10.4)).toBe('+2,1 п.п.');expect(points(8,10)).toBe('−2 п.п.');expect(points(5,5)).toBe('0 п.п.');expect(points(null,5)).toBeNull();
  expect(span({start:'2026-10-08',end:'2026-10-14'})).toBe('8 окт. – 14 окт.');
 });
 it('filters by problem and exports the table',()=>{
  const items=[card({id:'a',flags:['cart']}),card({id:'b',flags:['order']}),card({id:'c',causes:['WB: карточку открывали на 30 % реже']}),card({id:'d'})];
  expect(pick(items,'').map(i=>i.id)).toEqual(['a','b','c','d']);
  expect(pick(items,'cart').map(i=>i.id)).toEqual(['a']);
  expect(pick(items,'order').map(i=>i.id)).toEqual(['b']);
  expect(pick(items,'worse').map(i=>i.id)).toEqual(['c']);
  const rows=funnelRows([items[0]]);
  expect(rows[1]).toEqual(['1','Зефир','100','100','10','10','4','40','4000','','4,5','Редко кладут в корзину']);
 });
});
