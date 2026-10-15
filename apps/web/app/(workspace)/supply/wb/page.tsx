import {WbStockPage} from '../../../../features/supply/WbStock';
export default async function Page({searchParams}:{searchParams:Promise<{days?:string}>}){const q=await searchParams;return <WbStockPage period={q.days}/>;}
