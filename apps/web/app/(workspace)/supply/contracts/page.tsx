import {Contracts} from '../../../../features/supply/Contracts';
export default async function Page({searchParams}:{searchParams:Promise<{supplier?:string}>}){const q=await searchParams;return <Contracts supplier={q.supplier}/>;}
