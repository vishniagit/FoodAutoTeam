import {describe,it,expect} from 'vitest';
import {stockFilters,stockPage} from '../features/workspace/stockView';
const products=Array.from({length:113},(_,i)=>({name:`Товар ${i}`,code:`SKU${i}`,provider:i%2?'ozon':'wb',status:i<30?'out' as const:'ok' as const,available:10}));
describe('stock selection and bounded page',()=>{
 it('keeps whole-selection totals and makes every row reachable',()=>{
  const pages=Array.from({length:5},(_,i)=>stockPage(products,stockFilters(new URLSearchParams({page:String(i+1)}))));
  expect(pages.map(p=>p.visible.length)).toEqual([25,25,25,25,13]);
  expect(pages[0].filtered.reduce((n,p)=>n+p.available,0)).toBe(1130);
  expect(new Set(pages.flatMap(p=>p.visible.map(row=>row.code))).size).toBe(113);
 });
 it('combines provider, search and status while clamping an obsolete page',()=>{
  const filters=stockFilters(new URLSearchParams('provider=ozon&status=out&q=товар&page=99'));
  const page=stockPage(products,filters);
  expect(page.filtered).toHaveLength(15);expect(page.page).toBe(1);
  expect(page.visible.every(p=>p.provider==='ozon'&&p.status==='out')).toBe(true);
  expect(stockFilters(new URLSearchParams('page=NaN&provider=bad&status=bad'))).toMatchObject({page:1,provider:'all',status:'all'});
 });
});
