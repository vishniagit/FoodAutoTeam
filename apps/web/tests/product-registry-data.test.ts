import {beforeEach,expect,it,vi} from 'vitest';
import {catalogCollection,catalogCounts,filterCatalog} from '../features/products/ProductRegistryData';
import type {Product} from '../features/products/types';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const row=(id:string,provider='wb',days:string|null='30')=>({id,channels:{[provider]:{}},days_stock:days,attention:[]} as unknown as Product);
beforeEach(()=>{vi.mocked(api).mockReset()});
it('includes matching stock and marketplace products beyond the first API page',async()=>{
 const first=Array.from({length:1000},(_,index)=>row(String(index)));vi.mocked(api).mockResolvedValueOnce({items:first,total:1001}).mockResolvedValueOnce({items:[row('last','ozon','13')],total:1001});
 const data=await catalogCollection('&status=active',new AbortController().signal);
 expect(filterCatalog(data.items,{provider:'ozon',lowStock:true,problem:''}).map(product=>product.id)).toEqual(['last']);
 expect(vi.mocked(api).mock.calls[1][0]).toContain('offset=1000');expect(catalogCounts(data.items).stock).toBe(1);
});
it('rejects incomplete or repeated pages instead of reporting partial filter results',async()=>{
 vi.mocked(api).mockResolvedValueOnce({items:[row('a')],total:2}).mockResolvedValueOnce({items:[],total:2});
 await expect(catalogCollection('',new AbortController().signal)).rejects.toThrow('весь каталог');
 vi.mocked(api).mockReset().mockResolvedValue({items:[row('a')],total:2});
 await expect(catalogCollection('',new AbortController().signal)).rejects.toThrow('Каталог изменился');
});
it('keeps missing cost separate from operational attention and includes zero stock cover',()=>{
 const items=[{...row('cost'),attention:[{key:'cost'}]},{...row('risk','ozon','0'),attention:[{key:'stock'}]},row('unknown','wb',null)] as Product[];
 expect(catalogCounts(items)).toEqual({attention:1,cost:1,stock:1});
 expect(filterCatalog(items,{provider:'',lowStock:false,problem:'any'}).map(product=>product.id)).toEqual(['risk']);
});
