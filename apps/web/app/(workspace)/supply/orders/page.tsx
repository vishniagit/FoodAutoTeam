import {Orders} from '../../../../features/supply/Orders';
export default async function Page({searchParams}:{searchParams:Promise<{supplier?:string;sku?:string}>}){const q=await searchParams;return <Orders supplier={q.supplier} sku={q.sku}/>;}
