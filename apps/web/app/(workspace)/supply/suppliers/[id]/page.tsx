import {ObjectDetail} from '../../../../../features/workspace/ObjectDetail';
export default async function Page({params}:{params:Promise<{id:string}>}){const {id}=await params;return <ObjectDetail id={id} kind="supplier"/>;}
