import {productTabTarget} from './productTabs';
type Params={get:(key:string)=>string|null};
const CATALOG_KEYS=['q','status','offset','problem','view','period','from','to','provider','stock'];
/** Only catalog state travels back; a SKU from another workspace is never inherited. */
export function catalogParams(params:Params){const next=new URLSearchParams(),inherited=new URLSearchParams(params.get('catalog')??'');for(const key of CATALOG_KEYS){const value=params.get(key)??inherited.get(key);if(value)next.set(key,value)}return next;}
export function catalogHref(params:Params){const query=catalogParams(params);return '/products'+(query.size?'?'+query:'');}
export function productHref(id:string,params:Params,tab=''){const query=catalogParams(params),target=productTabTarget(tab);return '/products/'+encodeURIComponent(id)+(target.tab?'/'+target.tab:'')+(query.size?'?'+query:'')+(target.section?'#'+target.section:'');}
export function scopedItems<T extends {sku_id:string}>(items:T[],sku?:string){return sku?items.filter(item=>item.sku_id===sku):items;}
export function stateCounts<S extends string>(items:{state:S}[],states:readonly S[]){return Object.fromEntries(states.map(state=>[state,items.filter(item=>item.state===state).length])) as Record<S,number>;}
export const CREATIVE_ROUTES=['/products/design','/products/cards','/products/editor','/products/designer'];
export const SCOPED_ROUTES=[...CREATIVE_ROUTES,'/products/readiness','/products/specs','/products/attributes','/products/documents','/products/content','/products/samples','/supply/sourcing','/supply/lots','/supply/orders','/finance/lot-costs'];
export function selectedProduct(params:Params|null){return params?.get('designSku')||params?.get('sku')||undefined;}
export function scopedHref(path:string,sku:string,params?:Params){
 if(!SCOPED_ROUTES.includes(path))return path;
 const query=new URLSearchParams({[CREATIVE_ROUTES.includes(path)?'designSku':'sku']:sku});
 if(params){const catalog=catalogParams(params);if(catalog.size)query.set('catalog',catalog.toString())}
 return path+'?'+query;
}
