import {describe,expect,it} from 'vitest';
import {financeAnalytics,rankedProducts} from '../features/finance/analytics';
import type {FinanceOverview} from '../features/finance/Finance';

const product=(id:string,profit:string|null,revenue='100',shared=false):FinanceOverview['products'][number]=>({id,code:id,name:id,photo_url:null,linked:true,shared,units:2,revenue,fees:'-20',payout:'80',fees_complete:true,providers:['ozon'],cost:profit===null?null:'10',version:1,cogs:profit===null?null:'20',profit,margin:null});
const overview=():FinanceOverview=>({since:'2026-10-01',until:'2026-10-14',providers:[{provider:'ozon',name:'Ozon',label:'Основной',source:'Начисления',complete:true,revenue:'300',payout:'240',fees:'-60',lines:[{key:'commission',label:'Комиссия',amount:'-80'},{key:'other',label:'Прочее',amount:'20'}],unknown:[]}],total:{revenue:'300',fees:'-60',payout:'240',cogs:'200',cost_coverage:'100',profit:'40',profit_known:'40',complete:true},groups:[{key:'commission',label:'Комиссия'},{key:'other',label:'Прочее'},{key:'storage',label:'Хранение'}],products:[product('good','80'),product('loss','-40'),product('unknown',null),product('shared','-100','0',true)],gaps:[]});

describe('finance chart calculations',()=>{
 it('leaves an unverified Yandex payout missing on charts',()=>{
  const data=overview();data.providers.push({...data.providers[0],provider:'ym',name:'Яндекс Маркет',payout:'0',payout_known:false});
  expect(financeAnalytics(data).providers[1].payout).toBeNull();
 });
 it('counts actual products and preserves a negative margin',()=>{
  const data=overview();data.total.profit='-40';
  expect(financeAnalytics(data)).toMatchObject({units:6,profitable:1,losses:1,unknown:1,margin:-40*100/300});
 });
 it('keeps converted quantity unknown when one pack is not confirmed',()=>{
  const data=overview();data.products[0].units=null;
  expect(financeAnalytics(data).units).toBeNull();
  expect(financeAnalytics(data).profitable).toBe(1);
 });
 it('distinguishes missing profit, zero profit and a period without revenue',()=>{
  const data=overview();data.total.profit=null;
  expect(financeAnalytics(data).margin).toBeNull();
  data.total.profit='0';expect(financeAnalytics(data).margin).toBe(0);
  data.total.revenue='0';expect(financeAnalytics(data).margin).toBeNull();
 });
 it('combines deductions across accounts without treating refunds as expenses',()=>{
  const data=overview();data.providers.push({...data.providers[0],label:'Второй',lines:[{key:'commission',label:'Комиссия',amount:'-20'}]});
  expect(financeAnalytics(data).fees).toEqual([{name:'Комиссия',amount:100},{name:'Прочее',amount:-20}]);
  expect(financeAnalytics(data).providers.map(p=>p.name)).toEqual(['Ozon · Основной','Ozon · Второй']);
 });
 it('excludes shared expenses and missing profits, but includes unknown-cost products in revenue',()=>{
  const data=overview();
  expect(rankedProducts(data,'profit').map(p=>p.id)).toEqual(['good','loss']);
  expect(rankedProducts(data,'revenue').map(p=>p.id)).toEqual(['good','loss','unknown']);
  data.products.push(product('big-loss','-200'));
  expect(rankedProducts(data,'loss').map(p=>p.value)).toEqual([-200,-40]);
 });
 it('limits rankings to six and handles empty periods',()=>{
  const data=overview();data.products=Array.from({length:8},(_,i)=>product(String(i),String(i*10)));
  expect(rankedProducts(data,'profit').map(p=>p.value)).toEqual([70,60,50,40,30,20]);
  data.products=[];data.providers=[];
  expect(rankedProducts(data,'loss')).toEqual([]);
  expect(financeAnalytics(data)).toMatchObject({units:0,losses:0,unknown:0,providers:[],fees:[]});
 });
});
