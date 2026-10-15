import {Lots} from '../../../../features/supply/Lots';
export default async function Page({searchParams}:{searchParams:Promise<{lot?:string;disposal?:string;sku?:string}>}){const q=await searchParams;return <Lots lot={q.lot} disposal={q.disposal} sku={q.sku}/>;}
