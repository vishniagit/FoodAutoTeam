import Workspace from '../../../components/Workspace';
export default async function Legacy({params}:{params:Promise<{screen?:string[]}>}){const {screen}=await params;return <Workspace initialPage={screen?.[0]??'overview'}/>;}
