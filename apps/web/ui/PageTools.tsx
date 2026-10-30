'use client';
import Link from 'next/link';
import {useEffect,useId,useRef,useState,type ReactNode} from 'react';
import {ArrowLeft,ChevronRight,Ellipsis,Check} from 'lucide-react';
import {getPageGuide,pageBreadcrumbs} from '../lib/pageGuides';
import styles from './PageTools.module.css';
import {InstructionLink} from './InstructionLink';
import {useModuleVisibility} from './ModuleVisibilityContext';
import {HoverHelpToggle} from './HelpPreferences';

export function PageTools({path,permissions}:{path:string;permissions:string[]}){
 const {visible}=useModuleVisibility();
 const crumbs=pageBreadcrumbs(path,permissions).map(crumb=>({...crumb,href:crumb.href&&visible(crumb.href)?crumb.href:undefined})),parent=[...crumbs].reverse().find(crumb=>crumb.href);
 if(path.split('?')[0]==='/')return null;
 return <div className={styles.tools}><nav className={styles.breadcrumbs} aria-label="Путь к странице"><ol>{crumbs.map((crumb,index)=><li key={index}>{index>0&&<ChevronRight size={13} aria-hidden="true"/>}{crumb.href?<Link className="fat-link" href={crumb.href}>{crumb.label}</Link>:<span aria-current={index===crumbs.length-1?'page':undefined}>{crumb.label}</span>}</li>)}</ol></nav>{parent&&<nav className={styles.back} aria-label="Назад к разделу"><Link href={parent.href!}><ArrowLeft size={14} aria-hidden="true"/>{parent.label}</Link></nav>}</div>;
}
/** Page help and presentation controls live beside the heading, not above it. The panel is a
 * native popover anchored to its button: light dismiss, Escape and the top layer come from the
 * browser; CSS anchor positioning keeps it on screen. */
export function PageOptions({path,compact,onCompact,theme,children}:{path:string;compact:boolean;onCompact:(value:boolean)=>void;theme?:ReactNode;children?:ReactNode}){
 const guide=getPageGuide(path);
 const [helpOpen,setHelpOpen]=useState(false);
 const id=useId(),panel=useRef<HTMLDivElement>(null);
 const close=()=>{try{if(panel.current?.matches(':popover-open'))panel.current.hidePopover();}catch{}};
 useEffect(close,[path]);
 return <div className={styles.actions}><button type="button" className={styles.trigger} aria-label="Меню страницы" popoverTarget={id}><Ellipsis size={20} aria-hidden="true"/></button>
  <div id={id} popover="auto" ref={panel} className={styles.popover} data-page-popover>
  {children&&<div className={styles.extras} onClick={event=>{if((event.target as HTMLElement).closest('a,button'))close();}}>{children}</div>}
  <details className={styles.help} onToggle={event=>setHelpOpen(event.currentTarget.open)}><summary>Как работать</summary><strong>{guide.title}</strong><p>{guide.purpose}</p><ol className={styles.steps}>{guide.steps.map(step=><li key={step}>{step}</li>)}</ol>{helpOpen&&<InstructionLink path={path}/>}</details>
  <strong>Плотность интерфейса</strong><div className={styles.options} role="group" aria-label="Плотность интерфейса">{[{value:false,label:'Просторный'},{value:true,label:'Компактный'}].map(option=><button type="button" className="fat-control" key={option.label} aria-pressed={compact===option.value} onClick={()=>onCompact(option.value)}><span>{option.label}</span>{compact===option.value&&<Check size={16} aria-hidden="true"/>}</button>)}</div>{theme&&<><strong className={styles.group}>Тема</strong><div className={styles.options} role="group" aria-label="Тема">{theme}</div></>}<small className={styles.note}>Выбор сохраняется в этом браузере.</small>
  <HoverHelpToggle/><small className={styles.note}>Быстрое переключение: Ctrl + Alt + H.</small>
 </div></div>;
}
