import {Abc} from '../../../../features/sales/Abc';
export default async function Page({searchParams}:{searchParams:Promise<{days?:string}>}){const q=await searchParams;return <Abc period={q.days}/>;}
