import {api} from '../../lib/api';
import type {Product} from './types';
export type CatalogPage={items:Product[];total:number;since?:string;until?:string};
/** Read every existing API page before applying filters that the API does not offer. */
export async function catalogCollection(query:string,signal:AbortSignal){
 const items:Product[]=[],seen=new Set<string>();let total=0,since:string|undefined,until:string|undefined;
 do{
  const page=await api<CatalogPage>('/v2/products?limit=1000&offset='+items.length+query,'GET',undefined,{signal});total=page.total;since=page.since;until=page.until;
  for(const product of page.items){if(seen.has(product.id))throw new Error('Каталог изменился во время загрузки. Повторите поиск.');seen.add(product.id);items.push(product)}
  if(items.length<total&&!page.items.length)throw new Error('Не удалось загрузить весь каталог. Повторите поиск.');
 }while(items.length<total);
 return {items,total,since,until};
}
export function filterCatalog(items:Product[],{problem,provider,lowStock}:{problem:string;provider:string;lowStock:boolean}){
 return items.filter(product=>(!provider||Object.hasOwn(product.channels,provider))&&(!lowStock||product.days_stock!==null&&Number(product.days_stock)<21)&&(!problem||(product.attention??[]).some(flag=>problem==='any'?!['cost','data'].includes(flag.key):flag.key===problem)));
}
export function catalogCounts(items:Product[]){return {attention:items.filter(product=>(product.attention??[]).some(flag=>!['cost','data'].includes(flag.key))).length,cost:items.filter(product=>(product.attention??[]).some(flag=>flag.key==='cost')).length,stock:items.filter(product=>product.days_stock!==null&&Number(product.days_stock)<21).length}}
