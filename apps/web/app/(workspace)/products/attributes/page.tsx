import {Attributes} from '../../../../features/products/Attributes';
export default async function Page({searchParams}:{searchParams:Promise<{sku?:string}>}){const q=await searchParams;return <Attributes sku={q.sku}/>;}
