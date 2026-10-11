import {ProductLayout} from '../../../../features/products/ProductCard';
export default async function Layout({params,children}:{params:Promise<{sku:string}>;children:React.ReactNode}){const {sku}=await params;return <ProductLayout id={sku}>{children}</ProductLayout>;}
