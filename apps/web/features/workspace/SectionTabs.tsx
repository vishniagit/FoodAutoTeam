'use client';
import {usePathname} from 'next/navigation';
import {allowed,routes,sections} from '../../lib/nav';
import {Tabs} from '../../ui';
import {useSession} from './AppShell';

/** What the section's first screen is called in its tab row. */
const ROOT:Record<string,string>={'/products':'Реестр','/sales':'Сводка','/supply':'Что заказать','/finance':'Прибыль','/team':'Роли и задачи','/settings':'Состояние'};

export function sectionTabs(path:string,permissions:string[]){
 const root=sections.filter(s=>s.href.lastIndexOf('/')===0&&(path===s.href||path.startsWith(s.href+'/')))[0];
 if(!root)return [];
 return routes.filter(i=>(i.href===root.href||i.href.startsWith(root.href+'/'))&&allowed(i,permissions)).map(i=>i.href===root.href&&ROOT[i.href]?{...i,label:ROOT[i.href]}:i);
}

/** The tab row of the current section; nothing outside the six sections. */
export function SectionTabs(){
 const user=useSession(),path=usePathname();
 const items=sectionTabs(path,user.permissions);
 return items.length>1?<Tabs active={path} items={items}/>:null;
}
