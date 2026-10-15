import {Shipments} from '../../../../features/supply/Shipments';
export default async function Page({searchParams}:{searchParams:Promise<{sku?:string;units?:string}>}){const q=await searchParams;return <Shipments sku={q.sku} units={q.units?Number(q.units):undefined}/>;}
