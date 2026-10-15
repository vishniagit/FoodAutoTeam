import {Contracts} from '../../../../features/supply/Contracts';
export default async function Page({searchParams}:{searchParams:Promise<{supplier?:string;contract?:string}>}){const q=await searchParams;return <Contracts supplier={q.supplier} contract={q.contract}/>;}
