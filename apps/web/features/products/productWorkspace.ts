import type {User} from '../../lib/types';
import {scopedHref} from '../../lib/productContext';
/** Private query data is shared only within the same account and access policy. */
export const productWorkspaceScope=(user:User)=>JSON.stringify([user.tenant_id,user.id,user.roles,user.permissions]);
/** Preserve exact document/lot targets as well as the selected product and catalog return state. */
export function productWorkspaceHref(href:string,sku:string,params:{get:(key:string)=>string|null}){
 const source=new URL(href,'https://workspace.invalid'),target=new URL(scopedHref(source.pathname,sku,params),'https://workspace.invalid');
 for(const [key,value] of target.searchParams)source.searchParams.set(key,value);
 return source.pathname+(source.searchParams.size?'?'+source.searchParams:'')+source.hash;
}
