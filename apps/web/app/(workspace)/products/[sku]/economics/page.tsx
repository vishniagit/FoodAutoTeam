import {redirect} from 'next/navigation';
import {productHref} from '../../../../../lib/productContext';
export default async function Page({params,searchParams}:{params:Promise<{sku:string}>;searchParams:Promise<Record<string,string|string[]|undefined>>}){
 const {sku}=await params,query=await searchParams;
 redirect(productHref(sku,{get:key=>{const value=query[key];return Array.isArray(value)?value[0]??null:value??null}},'economics'));
}
