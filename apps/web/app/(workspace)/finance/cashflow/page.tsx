import {SupplierPayments} from '../../../../features/finance/SupplierPayments';
export default async function Page({searchParams}:{searchParams:Promise<{order?:string}>}){const q=await searchParams;return <SupplierPayments order={q.order}/>;}
