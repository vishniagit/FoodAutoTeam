import {ProductTab} from '../../../../../features/products/ProductCard';
import {ProductChanges} from '../../../../../features/products/ProductChanges';
export default async function Page({params}:{params:Promise<{sku:string}>}){const {sku}=await params;return <><ProductChanges id={sku}/><ProductTab tab="history"/></>;}
