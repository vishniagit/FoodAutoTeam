import {redirect} from 'next/navigation';
import {MyDay} from '../../features/workspace/MyDay';
export default async function Page({searchParams}:{searchParams:Promise<{workKind?:string;workId?:string}>}){const q=await searchParams;if(q.workId&&q.workKind==='task')redirect('/tasks/'+encodeURIComponent(q.workId));if(q.workId&&q.workKind==='approval')redirect('/tasks/approvals?id='+encodeURIComponent(q.workId));return <MyDay/>;}
