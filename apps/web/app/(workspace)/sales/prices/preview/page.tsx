import {PricePreview} from '../../../../../features/sales/PricePreview';
export default async function Page({searchParams}:{searchParams:Promise<{sku?:string}>}){const q=await searchParams;return <PricePreview sku={q.sku??null}/>;}
