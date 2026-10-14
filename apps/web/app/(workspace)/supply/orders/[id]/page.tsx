import {Orders} from '../../../../../features/supply/Orders';
export default async function Page({params}:{params:Promise<{id:string}>}){const {id}=await params;return <Orders focus={id}/>;}
