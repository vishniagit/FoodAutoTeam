import {redirect} from 'next/navigation';
export default async function Page({searchParams}:{searchParams:Promise<Record<string,string|string[]|undefined>>}){
 const params=await searchParams,query=new URLSearchParams();
 for(const key of ['from','to','period','campaign','model','warehouse']){const value=params[key];if(typeof value==='string')query.set(key,value)}
 query.set('provider','ym');redirect('/sales?'+query);
}
