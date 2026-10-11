import {Tasks} from '../../../../features/tasks/Tasks';
export default async function Page({params}:{params:Promise<{id:string}>}){const {id}=await params;return <Tasks id={id}/>;}
