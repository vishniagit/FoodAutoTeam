import {describe,expect,it} from 'vitest';
import {attention,moved,rows,stockNote,type Item} from '../features/sales/Abc';
import {csv,decimal} from '../lib/csv';
import {core,geoRows,part,type Place} from '../features/sales/Geo';

const item=(x:Partial<Item>):Item=>({id:'1',code:'1',name:'Товар',photo_url:null,linked:true,grade:'A',share:'10.0',cumulative:'10.0',revenue:'100',previous_revenue:'100',units:1,channels:{},previous_grade:'A',stock:[],xyz:'X',variation:12,...x});
const place=(name:string,share:number):Place=>({name,units:share,returns:0,revenue:'0',previous_units:0,share});

describe('ABC analysis',()=>{
 it('names how the group changed',()=>{
  expect(moved({grade:'A',previous_grade:'A'})).toBeNull();
  expect(moved({grade:'B',previous_grade:'A'})).toBe('опустился из A');
  expect(moved({grade:'A',previous_grade:'C'})).toBe('поднялся из C');
  expect(moved({grade:'C',previous_grade:null})).toBe('новый в продажах');
 });
 it('puts stock warnings in words',()=>{
  expect(stockNote([{provider:'wb',out:true,days:0},{provider:'ozon',out:false,days:6}])).toBe('нет на складах WB · Ozon: на 6 дн.');
  expect(stockNote([])).toBe('');
  expect(stockNote([{provider:'wb',out:false,days:0}])).toBe('WB: меньше чем на день');
 });
 it('lists leaders running out and leaders that slipped',()=>{
  const items=[item({code:'a',stock:[{provider:'wb',out:true,days:0}]}),item({code:'b'}),item({code:'c',grade:'B',previous_grade:'B',stock:[{provider:'wb',out:true,days:0}]}),item({code:'d',grade:'C',previous_grade:'A'})];
  const look=attention(items);
  expect(look.short.map(i=>i.code)).toEqual(['a']);
  expect(look.slipped.map(i=>i.code)).toEqual(['d']);
 });
});

describe('sales geography',()=>{
 it('shows small shares as words, not zero',()=>{
  expect(part(0,10)).toBe('—');expect(part(1,10)).toBe('10 %');expect(part(1,300)).toBe('меньше 1 %');expect(part(1,0)).toBe('—');
 });
 it('finds the regions that bring half of the units',()=>{
  expect(core([place('Москва',30),place('МО',25),place('СПб',10)]).map(p=>p.name)).toEqual(['Москва','МО']);
  expect(core([place('Москва',60),place('МО',25)]).map(p=>p.name)).toEqual(['Москва']);
  expect(core([])).toEqual([]);
 });
});

describe('downloads',()=>{
 it('writes a CSV Excel opens in Russian',()=>{
  expect(csv([['a','b;c'],['x "y"','1']])).toBe('﻿a;"b;c"\n"x ""y""";1');
  expect(decimal('12.5')).toBe('12,5');
 });
 it('lists ABC rows with demand and stock',()=>{
  const r=rows([item({code:'7',name:'Зефир',revenue:'1000.50',channels:{wb:'1000.50'},stock:[{provider:'wb',out:true,days:0}]}),item({xyz:null,variation:null})]);
  expect(r[0][3]).toBe('Спрос');
  expect(r[1]).toEqual(['7','Зефир','A','X','12','1000,50','10,0','10,0','100','1','WB','нет на складах WB']);
  expect(r[2][3]).toBe('');expect(r[2][4]).toBe('');
 });
 it('lists districts, regions and countries in one sheet',()=>{
  const p:Place={name:'Москва',area:'Центральный',units:3,returns:1,revenue:'2000.00',previous_units:2,share:60.5};
  const r=geoRows({days:30,since:'',until:'',product:null,connected:true,okrugs:[{...p,name:'ЦФО'}],regions:[p],countries:[{...p,name:'Россия',area:undefined}]});
  expect(r.map(x=>x[0])).toEqual(['Уровень','Округ','Регион','Страна']);
  expect(r[2]).toEqual(['Регион','Москва','Центральный','3','2','60,5','2000,00','1']);
 });
});
