'use client';
import Link from 'next/link';
import {usePathname,useSearchParams} from 'next/navigation';
import {useEffect,useId,useRef} from 'react';
import {Check,ChevronDown,ChevronLeft,ChevronRight} from 'lucide-react';
import {workspaceNavigation} from '../../lib/workspaceNavigation';
import {workspaceHref} from '../../lib/workspaceHref';
import styles from './WorkspaceTabs.module.css';
import {useModuleVisibility} from './ModuleVisibility';
import {useTabScroll} from '../../ui/useTabScroll';
type Item={href:string;label:string;selected:boolean;count?:number};
function NavigationRow({items,label,groups=false}:{items:Item[];label:string;groups?:boolean}){
 const selected=items.find(item=>item.selected)??items[0];
 const {ref,edges,scroll}=useTabScroll(items.map(item=>item.href+item.selected).join('|'));
 const id=useId(),sheet=useRef<HTMLDivElement>(null),title=label.replace('Вкладки: ','');
 const close=()=>{try{if(sheet.current?.matches(':popover-open'))sheet.current.hidePopover();}catch{}};
 useEffect(close,[selected?.href]);
 return <><div className={styles.mobile}><button type="button" className={styles.picker} popoverTarget={id} aria-label={"Раздел: "+(selected?.label??"")}><small>Раздел</small><b>{selected?.label}</b><ChevronDown size={18} aria-hidden="true"/></button><div id={id} popover="auto" ref={sheet} className={styles.sheet}><nav aria-label={'Раздел: '+title}><strong>{title}</strong>{items.map(item=><Link key={item.href} href={item.href} scroll={false} onClick={close} aria-current={item.selected?(groups?'true':'page'):undefined}><span>{item.label}</span>{item.count!==undefined&&<span className={styles.count}>{item.count}</span>}{item.selected&&<Check size={18} aria-hidden="true"/>}</Link>)}</nav></div></div><div className={styles.row} data-groups={groups}>{edges.left&&<button type="button" className={styles.arrow} aria-label={'Предыдущие вкладки: '+label} onClick={()=>scroll(-1)}><ChevronLeft size={15} aria-hidden="true"/></button>}<nav ref={ref} className={styles.links} aria-label={label}>{items.map(item=><Link key={item.href} href={item.href} scroll={false} className={styles.link} aria-current={item.selected?(groups?'true':'page'):undefined}>{item.label}{item.count!==undefined&&<span className={styles.count} aria-hidden="true">{item.count}</span>}</Link>)}</nav>{edges.right&&<button type="button" className={styles.arrow} aria-label={'Следующие вкладки: '+label} onClick={()=>scroll(1)}><ChevronRight size={15} aria-hidden="true"/></button>}</div></>;
}
/** Only tabs belonging to an object remain in the content area. */
export function WorkspaceTabs({permissions,roles=[]}:{permissions:string[];roles?:string[]}){
 const {hiddenModules}=useModuleVisibility();
 const path=usePathname(),params=useSearchParams(),object=workspaceNavigation(path,permissions,params,roles,hiddenModules)?.object;
 if(!object)return null;
 return <section className={styles.navigation} data-ui="object-navigation" aria-label={'Объект: '+object.label}><NavigationRow label={'Вкладки: '+object.label} items={object.tabs.map(item=>({...item,href:workspaceHref(item.href,path,params),selected:item.href===path}))}/></section>;
}
