import {describe,expect,it} from 'vitest';
import {partsFor} from '../features/finance/LotSplit';

describe('shared bill parts',()=>{
 it('gives each lot its own part of every charge',()=>{
  const result={charges:[{charge_id:'c1',kind:'freight' as const,method:'quantity' as const,amount:'100.00',source_ref:'Счёт ТК 1',shares:[{receipt_id:'a',amount:'25.00'},{receipt_id:'b',amount:'75.00'}]},
   {charge_id:'c2',kind:'duty' as const,method:'purchase_value' as const,amount:'0.01',source_ref:'ДТ 7',shares:[{receipt_id:'a',amount:'0.00'},{receipt_id:'b',amount:'0.01'}]}]};
  expect(partsFor(result,'a')).toEqual([{kind:'freight',amount:'25.00',source_ref:'Счёт ТК 1 · доля общего счёта'}]);
  expect(partsFor(result,'b').map(x=>x.amount)).toEqual(['75.00','0.01']);
  expect(partsFor(result,'z')).toEqual([]);
 });
});
