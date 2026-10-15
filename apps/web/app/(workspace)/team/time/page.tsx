import {TeamTime} from '../../../../features/team/TeamTime';
export default async function Page({searchParams}:{searchParams:Promise<{days?:string}>}){const q=await searchParams;return <TeamTime period={q.days}/>;}
