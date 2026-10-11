import {QueryClient} from '@tanstack/react-query';
export function createQueryClient(){return new QueryClient({defaultOptions:{queries:{staleTime:30_000,retry:(count,error)=>!(error as {status?:number}).status||((error as {status?:number}).status??0)>=500?count<1:false,refetchOnWindowFocus:false}}});}
