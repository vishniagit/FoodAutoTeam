import {InventoryIssues} from '../../../../features/supply/InventoryIssues';
export default async function Page({searchParams}:{searchParams:Promise<{sku?:string;reference?:string}>}){const q=await searchParams;return <InventoryIssues sku={q.sku} reference={q.reference}/>;}
