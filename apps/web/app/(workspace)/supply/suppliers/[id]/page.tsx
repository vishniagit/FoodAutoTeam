import {Suppliers} from '../../../../../features/supply/Suppliers';
export default async function Page({params}:{params:Promise<{id:string}>}){const {id}=await params;return <Suppliers focus={id}/>;}
