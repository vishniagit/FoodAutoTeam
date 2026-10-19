import {notFound} from 'next/navigation';
import {retainedTools} from '../../../../lib/retainedTools';
import {RetainedTool} from '../../../../features/workspace/RetainedTool';
export default async function Page({params}:{params:Promise<{tool:string}>}){
 const {tool:id}=await params,tool=retainedTools.find(t=>t.id===id);
 if(!tool)notFound();
 return <RetainedTool id={id}/>;
}
