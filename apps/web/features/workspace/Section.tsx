'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useSession} from './AppShell';
import {EntityHeader,Tabs} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {LegacyModule} from './LegacyModule';
// Same first-tab names as the redesigned section pages.
const rootLabels:Record<string,string>={'/sales':'Сводка','/finance':'Прибыль','/supply':'Что заказать','/settings':'Состояние'};
export function Section({title,module,root}:{title:string;module?:string;root:string}){const user=useSession(),path=usePathname();const links=routes.filter(i=>(i.href===root||i.href.startsWith(root+'/'))&&allowed(i,user.permissions)).map(i=>i.href===root&&rootLabels[root]?{...i,label:rootLabels[root]}:i);return <><EntityHeader title={title}/><Tabs active={path} items={links}/>{module?<LegacyModule module={module}/>:<div className="fat-grid">{links.filter(i=>i.href!==path).map(i=><section className="fat-panel" key={i.href}><h2><Link href={i.href}>{i.label} →</Link></h2></section>)}</div>}</>;}
