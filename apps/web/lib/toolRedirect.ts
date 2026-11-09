import type {RetainedTool} from './navigation/legacyEntries';

type Query=Record<string,string|string[]|undefined>;
/** Historical bookmarks carry context, never an arbitrary redirect destination. */
export function toolRedirectHref(tool:RetainedTool,query:Query={}){
 const target=new URL(tool.href,'https://workspace.local');
 const keys=['sku','designSku','catalog','from','to','period','id','doc','lot','asset','project','month','provider','q'];
 if(target.pathname==='/tasks')keys.push('scope','role','source','status','view','create','queue');
 if(target.pathname.startsWith('/finance/')||target.pathname.startsWith('/settings/'))keys.push('tab','setup','notifications');
 for(const key of keys){const value=query[key];if(typeof value==='string'&&!target.searchParams.has(key))target.searchParams.set(key,value)}
 return target.pathname+target.search+target.hash;
}
