type Params={get:(key:string)=>string|null};
export const marketplacePaths=['/sales','/sales/report','/sales/trends','/sales/funnel','/sales/ads','/sales/prices','/sales/prices/promos','/sales/reviews','/sales/reviews/questions','/supply/stock','/finance','/finance/payouts','/products/quality'];
export function marketplaceProvider(params:Params){const value=params.get('provider');return value==='wb'||value==='ozon'||value==='ym'?value:'all';}
/** Only compatible marketplace screens share these filters. */
export function marketplaceHref(target:string,path:string,params:Params){
 const [pathname,search='']=target.split('?');
 if(!marketplacePaths.includes(path)||!marketplacePaths.includes(pathname))return target;
 const next=new URLSearchParams(search);
 for(const key of ['from','to','period','provider']){const value=params.get(key);if(value&&!next.has(key))next.set(key,value);}
 return pathname+(next.size?'?'+next:'');
}
