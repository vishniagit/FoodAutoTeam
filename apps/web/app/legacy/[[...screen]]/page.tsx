import {notFound,redirect} from 'next/navigation';
import {retainedTools} from '../../../lib/retainedTools';
export default async function Legacy({params,searchParams}:{params:Promise<{screen?:string[]}>;searchParams:Promise<Record<string,string|string[]|undefined>>}){
 const {screen}=await params,tool=retainedTools.find(t=>t.id===(screen?.[0]??'overview'));
 if(!tool)notFound();
 const query=await searchParams,target=new URL(tool.href,'https://workspace.local');
 for(const key of ['sku','designSku','catalog','from','to','period','id','doc','lot','asset','project']){const value=query[key];if(typeof value==='string')target.searchParams.set(key,value)}
 redirect(target.pathname+target.search);
}
