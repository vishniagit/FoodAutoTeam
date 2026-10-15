import {Sourcing} from '../../../../features/supply/Sourcing';
export default async function Page({searchParams}:{searchParams:Promise<{supplier?:string}>}){const q=await searchParams;return <Sourcing supplier={q.supplier}/>;}
