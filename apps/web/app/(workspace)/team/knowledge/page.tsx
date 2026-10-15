import {Knowledge} from '../../../../features/team/Knowledge';
export default async function Page({searchParams}:{searchParams:Promise<{doc?:string}>}){const q=await searchParams;return <Knowledge doc={q.doc}/>;}
