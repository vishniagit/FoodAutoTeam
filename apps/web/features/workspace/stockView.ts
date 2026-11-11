import {textMatches} from '../../lib/textSearch';
export const STOCK_PAGE_SIZE=25;
export const STOCK_STATUSES=['unknown','out','own','one_region','deficit','ok','idle'] as const;
export type StockStatus=typeof STOCK_STATUSES[number];
export function stockFilters(params:Pick<URLSearchParams,'get'>){
 const status=params.get('status')??'all',provider=params.get('provider')??'all',requested=Number(params.get('page')??1);
 return {status:STOCK_STATUSES.includes(status as StockStatus)?status as StockStatus:'all' as const,
  provider:provider==='wb'||provider==='ozon'||provider==='ym'?provider:'all' as const,q:(params.get('q')??'').slice(0,160),
  page:Number.isSafeInteger(requested)&&requested>0?requested:1};
}
export function stockPage<T extends {name:string;code:string;provider:string;status:StockStatus}>(products:T[],filters:ReturnType<typeof stockFilters>){
 const searched=products.filter(p=>(filters.provider==='all'||p.provider===filters.provider)&&textMatches(filters.q,p.name,p.code));
 const filtered=searched.filter(p=>filters.status==='all'||p.status===filters.status);
 const pages=Math.max(1,Math.ceil(filtered.length/STOCK_PAGE_SIZE)),page=Math.min(filters.page,pages);
 return {searched,filtered,page,pages,visible:filtered.slice((page-1)*STOCK_PAGE_SIZE,page*STOCK_PAGE_SIZE)};
}
