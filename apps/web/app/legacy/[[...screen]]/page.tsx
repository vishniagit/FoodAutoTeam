import {notFound,redirect} from 'next/navigation';
import {retainedTools} from '../../../lib/retainedTools';
import {toolRedirectHref} from '../../../lib/toolRedirect';
export default async function Legacy({params,searchParams}:{params:Promise<{screen?:string[]}>;searchParams:Promise<Record<string,string|string[]|undefined>>}){
 const {screen}=await params,tool=retainedTools.find(t=>t.id===(screen?.[0]??'overview'));
 if(!tool)notFound();
 redirect(toolRedirectHref(tool,await searchParams));
}
