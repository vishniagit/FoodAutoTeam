import {Specs} from '../../../../features/products/Specs';
export default async function Page({searchParams}:{searchParams:Promise<{sku?:string}>}){const q=await searchParams;return <Specs sku={q.sku}/>;}
