import {ReviewQueue} from '../../../../../features/sales/ReviewQueue';
export default async function Page({searchParams}:{searchParams:Promise<{review?:string}>}){const q=await searchParams;return <ReviewQueue focus={q.review}/>;}
