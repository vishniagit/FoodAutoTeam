import {hashKey,QueryClient} from '@tanstack/react-query';
/** Keep feature prefixes intact for invalidation; private caches also namespace every query hash. */
export function createQueryClient(scope?:string){return new QueryClient({defaultOptions:{queries:{staleTime:30_000,retry:(count,error)=>!(error as {status?:number}).status||((error as {status?:number}).status??0)>=500?count<1:false,refetchOnWindowFocus:false,...(scope?{queryKeyHashFn:(key:readonly unknown[])=>hashKey([scope,...key])}:{})}}});}
