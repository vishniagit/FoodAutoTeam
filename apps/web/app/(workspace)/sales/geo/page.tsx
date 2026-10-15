import {SalesGeo} from '../../../../features/sales/Geo';
export default async function Page({searchParams}:{searchParams:Promise<{days?:string;sku?:string}>}){const q=await searchParams;return <SalesGeo period={q.days} sku={q.sku}/>;}
