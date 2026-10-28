'use client';
import Link from 'next/link';
import {usePathname,useSearchParams} from 'next/navigation';
import {ChevronLeft,ChevronRight} from 'lucide-react';
import {workspaceNavigation} from '../../lib/workspaceNavigation';
import {workspaceHref} from '../../lib/workspaceHref';
import styles from './WorkspaceTabs.module.css';
import {useModuleVisibility} from './ModuleVisibility';
import {useTabScroll} from '../../ui/useTabScroll';
type Item={href:string;label:string;selected:boolean;count?:number};
function NavigationRow({items,label,groups=false}:{items:Item[];label:string;groups?:boolean}){
 const selected=items.find(item=>item.selected)??items[0];
 const {ref,edges,scroll}=useTabScroll(items.map(item=>item.href+item.selected).join('|'));
 return <><label className={styles.mobile}><span>Раздел</span><select aria-label={label.replace('Вкладки:','Раздел:')} value={selected?.href??''} onChange={event=>{const anchor=Array.from(ref.current?.querySelectorAll<HTMLAnchorElement>('a')??[]).find(link=>link.getAttribute('href')===event.target.value);anchor?.click();event.currentTarget.value=selected?.href??''}}>{items.map(item=><option key={item.href} value={item.href}>{item.label}{item.count!==undefined?' ('+item.count+')':''}</option>)}</select></label><div className={styles.row} data-groups={groups}>{edges.left&&<button type="button" className={styles.arrow} aria-label={'Предыдущие вкладки: '+label} onClick={()=>scroll(-1)}><ChevronLeft size={15} aria-hidden="true"/></button>}<nav ref={ref} className={styles.links} aria-label={label}>{items.map(item=><Link key={item.href} href={item.href} scroll={false} className={styles.link} aria-current={item.selected?(groups?'true':'page'):undefined}>{item.label}{item.count!==undefined&&<span className={styles.count} aria-hidden="true">{item.count}</span>}</Link>)}</nav>{edges.right&&<button type="button" className={styles.arrow} aria-label={'Следующие вкладки: '+label} onClick={()=>scroll(1)}><ChevronRight size={15} aria-hidden="true"/></button>}</div></>;
}
/** Only tabs belonging to an object remain in the content area. */
export function WorkspaceTabs({permissions,roles=[]}:{permissions:string[];roles?:string[]}){
 const {hiddenModules}=useModuleVisibility();
 const path=usePathname(),params=useSearchParams(),object=workspaceNavigation(path,permissions,params,roles,hiddenModules)?.object;
 if(!object)return null;
 return <section className={styles.navigation} data-ui="object-navigation" aria-label={'Объект: '+object.label}><NavigationRow label={'Вкладки: '+object.label} items={object.tabs.map(item=>({...item,href:workspaceHref(item.href,path,params),selected:item.href===path}))}/></section>;
}
