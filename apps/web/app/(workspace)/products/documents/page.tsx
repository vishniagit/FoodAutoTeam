import {QualityDocs} from '../../../../features/products/QualityDocs';
export default async function Page({searchParams}:{searchParams:Promise<{doc?:string}>}){const q=await searchParams;return <QualityDocs doc={q.doc}/>;}
