import {notFound,redirect} from 'next/navigation';
import {retainedTools} from '../../../../lib/retainedTools';
import {toolRedirectHref} from '../../../../lib/toolRedirect';
import {RetainedTool} from '../../../../features/workspace/RetainedTool';
export default async function Page({params,searchParams}:{params:Promise<{tool:string}>;searchParams:Promise<Record<string,string|string[]|undefined>>}){
 const {tool:id}=await params,tool=retainedTools.find(t=>t.id===id);
 if(!tool)notFound();
 if(!tool.retained)redirect(toolRedirectHref(tool,await searchParams));
 return <RetainedTool id={id}/>;
}
