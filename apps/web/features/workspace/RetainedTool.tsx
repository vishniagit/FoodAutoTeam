'use client';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import {useRouter} from 'next/navigation';
import {useSession} from './AppShell';
import {retainedTools,retainedAllowed,toolTarget} from '../../lib/retainedTools';
import {workspaceSections,routeFor,allowed} from '../../lib/nav';
import {PageHeader,ErrorState,Skeleton} from '../../ui';
import styles from './RetainedTool.module.css';
const Workspace=dynamic(()=>import('../../components/Workspace'),{loading:()=> <Skeleton/>});
export function RetainedTool({id}:{id:string}){
 const user=useSession(),router=useRouter(),tool=retainedTools.find(t=>t.id===id);
 if(!tool)return <ErrorState error={new Error('Инструмент не найден')}/>;
 if(!retainedAllowed(tool,user))return <ErrorState error={Object.assign(new Error('Для этого инструмента нужны дополнительные права'),{status:403})}/>;
 const root=routeFor(tool.root),back=root&&allowed(root,user.permissions)?tool.root:workspaceSections(user.permissions).find(s=>s.label===tool.spaceLabel)?.href??'/';
 return <div className={styles.frame}><PageHeader title={tool.label} subtitle={tool.spaceLabel+' · служебный инструмент'} menu={<Link className="fat-link" href={tool.retained?back:tool.href}>{'Открыть раздел «'+tool.spaceLabel+'»'}</Link>}/><div className={styles.body} data-ui="retained-tool-body"><Workspace key={id} initialPage={id} embeddedUser={user} onNavigate={(next,target)=>router.push(target?target.kind==='task'?'/tasks/'+encodeURIComponent(target.id):'/tools/approvals?workKind=approval&workId='+encodeURIComponent(target.id):toolTarget(next))}/></div></div>;
}
