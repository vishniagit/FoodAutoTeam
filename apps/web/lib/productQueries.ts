import type {QueryClient} from '@tanstack/react-query';
/** Facts are shared by product data, readiness and creative sources in the private session cache. */
export function invalidateProductFacts(client:QueryClient,sku:string){
 const aggregates=new Set(['products','products-attention','products-fill','readiness','pipeline','specs','attributes','quality-docs','document-history','content-report']);
 return client.invalidateQueries({predicate:query=>query.queryKey.includes(sku)||aggregates.has(String(query.queryKey[0]))});
}
