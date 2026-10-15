import {QualityDocs} from '../../../../features/products/QualityDocs';
export default async function Page({searchParams}:{searchParams:Promise<{doc?:string;sku?:string}>}){const q=await searchParams;return <QualityDocs doc={q.doc} sku={q.sku}/>;}
