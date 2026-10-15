import {Clients} from '../../../../features/sales/Clients';
export default async function Page({searchParams}:{searchParams:Promise<{deal?:string;step?:string;customer?:string}>}){const q=await searchParams;return <Clients deal={q.deal} step={q.step} customer={q.customer}/>;}
