import type {User} from './types';
import {retainedToolEntries,type RetainedTool} from './navigation/legacyEntries';
import {moduleVisible} from './moduleVisibility';
export type {RetainedTool} from './navigation/legacyEntries';
export const retainedTools:RetainedTool[]=retainedToolEntries;
/** Keep the 86 original entry points for bookmarks; only 49 real tools belong in the catalog. */
export const serviceTools=retainedTools.filter(tool=>tool.retained);
export function toolByPath(path:string){const id=path.split('?')[0].match(/^\/tools\/([^/]+)$/)?.[1];return retainedTools.find(tool=>tool.id===id||(tool.id==='designer'&&path.split('?')[0]==='/products/designer'))}
export function retainedAllowed(tool:RetainedTool,user:Pick<User,'roles'|'permissions'>,hidden:readonly string[]=[]){
 if(!moduleVisible(tool.href,hidden))return false;
 const can=(permission:string)=>user.permissions.includes(permission);
 if(tool.id==='access-policies')return user.roles.includes('admin')&&can('team.write');
 if(tool.id==='supplier-sku-conditions')return can('catalog.read')&&(can('suppliers.read')||can('procurement.read'));
 if(tool.id==='pii-lifecycle')return can('reviews.read')||can('crm.read');
 if(tool.id==='content-experiments')return can('content.read')||can('sales.read');
 if(tool.id==='order-payments')return can('procurement.read')||can('finance.read');
 return !tool.permission||can(tool.permission);
}
export function toolTarget(id:string){return retainedTools.find(tool=>tool.id===id)?.href??'/'}
