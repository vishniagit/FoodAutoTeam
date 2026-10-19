import {describe,expect,it,vi} from 'vitest';
import {partsFor,transferSplit} from '../features/finance/LotSplit';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));

describe('shared bill parts',()=>{
 it('continues after a partial failure and reconciles a committed draft whose response was lost',async()=>{
  const lots=[1,2,3].map(n=>({receipt_id:'r'+n,receipt_version:2,order_version:3,lot:'L'+n,sku_name:'Товар',received:10,unit_purchase_cost:'20',existing_cost_id:null}));
  const result={totals:{purchase_cost:'600',additional_cost:'3',total_cost:'603'},charges:[{charge_id:'c',kind:'freight' as const,method:'quantity' as const,amount:'3',source_ref:'Счёт 10',shares:lots.map(l=>({receipt_id:l.receipt_id,amount:'1'}))}],lots:[]};
  const committed:{receipt_id:string;note:string}[]=[{receipt_id:'r3',note:'Другой расчёт'}];let fail=true;
  vi.mocked(api).mockImplementation(async(path,method,body)=>{if(method!=='POST')return [...committed];const row=body as {receipt_id:string;note:string};committed.push(row);if(row.receipt_id==='r2'&&fail){fail=false;throw new Error('Ответ потерян')}return {id:row.receipt_id}});
  const first=await transferSplit(lots,result,'saved-allocation','2026-10-17','Источник');
  expect(first.made).toEqual(['L1']);expect(first.skipped).toEqual(['L3']);expect(first.failed).toEqual([{lot:'L2',message:'Ответ потерян'}]);
  const retry=await transferSplit(lots,result,'saved-allocation','2026-10-17','Источник');
  expect(retry.made).toEqual(['L1','L2']);expect(retry.failed).toEqual([]);expect(vi.mocked(api).mock.calls.filter(c=>c[1]==='POST')).toHaveLength(2);
 });
 it('gives each lot its own part of every charge',()=>{
  const result={charges:[{charge_id:'c1',kind:'freight' as const,method:'quantity' as const,amount:'100.00',source_ref:'Счёт ТК 1',shares:[{receipt_id:'a',amount:'25.00'},{receipt_id:'b',amount:'75.00'}]},
   {charge_id:'c2',kind:'duty' as const,method:'purchase_value' as const,amount:'0.01',source_ref:'ДТ 7',shares:[{receipt_id:'a',amount:'0.00'},{receipt_id:'b',amount:'0.01'}]}]};
  expect(partsFor(result,'a')).toEqual([{kind:'freight',amount:'25.00',source_ref:'Счёт ТК 1 · доля общего счёта'}]);
  expect(partsFor(result,'b').map(x=>x.amount)).toEqual(['75.00','0.01']);
  expect(partsFor(result,'z')).toEqual([]);
 });
});

it('stops starting further lot writes after the transfer is aborted',async()=>{
 const controller=new AbortController();vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='POST'){controller.abort();return {}}return []});
 const lots=[{receipt_id:'r1',receipt_version:1,lot:'L1',order_version:1,sku_name:'Товар',received:1,unit_purchase_cost:'10',existing_cost_id:null},{receipt_id:'r2',receipt_version:1,lot:'L2',order_version:1,sku_name:'Товар 2',received:1,unit_purchase_cost:'10',existing_cost_id:null}];
 const result={charges:[],totals:{purchase_cost:'20',additional_cost:'0',total_cost:'20'},lots:lots.map(l=>({receipt_id:l.receipt_id,purchase_cost:'10',additional_cost:'0',total_cost:'10',unit_calculation:{unit_cost_rounded:'10'}}))};
 await transferSplit(lots,result,'allocation','2026-10-18','Счёт',controller.signal);expect(vi.mocked(api).mock.calls.filter(c=>c[1]==='POST')).toHaveLength(1);
});
