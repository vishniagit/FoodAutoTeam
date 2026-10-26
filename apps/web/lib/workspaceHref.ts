import {salesHref} from './salesContext';
import {marketplaceHref} from './marketplaceContext';
import {routes} from './nav';
import {catalogHref,scopedHref,selectedProduct} from './productContext';
type Params={get:(key:string)=>string|null};
/** The sidebar and page tabs carry exactly the same product and task context. */
export function workspaceHref(target:string,path:string,params:Params){
 if((path==='/finance/pnl'||path.startsWith('/finance/pnl/'))&&(target==='/finance/pnl'||target.startsWith('/finance/pnl/'))){
  const month=params.get('month');return target+(month?'?month='+encodeURIComponent(month):'');
 }
 if(path.startsWith('/finance/calculations')&&target.startsWith('/finance/calculations')){
  const query=new URLSearchParams();
  for(const key of ['sku','as_of']){const value=params.get(key);if(value)query.set(key,value)}
  return target+(query.size?'?'+query:'');
 }
 const marketplace=marketplaceHref(target,path,params);if(marketplace!==target)return marketplace;
 const sales=salesHref(target,path,params);if(sales!==target)return sales;
 if((path==='/finance/wb'||path.startsWith('/finance/wb/'))&&(target==='/finance/wb'||target.startsWith('/finance/wb/'))){
  const query=new URLSearchParams();
  for(const key of ['from','to','report','currency','account_id']){const value=params.get(key);if(value)query.set(key,value)}
  return target+(query.size?'?'+query:'');
 }
 if(target.startsWith('/tools/'))return target;
 if(target.startsWith('/tasks?')){
  const query=new URLSearchParams(target.split('?')[1]);
  if(path==='/tasks')for(const key of ['view','q','role','source','status','sort','layout']){const value=params.get(key);if(value)query.set(key,value)}
  return '/tasks?'+query;
 }
 const sku=selectedProduct(params)??(!routes.some(route=>route.href===path)?path.match(/^\/products\/([^/]+)/)?.[1]:undefined);
 return sku?target==='/products'?catalogHref(params):scopedHref(target,sku,params):target;
}
