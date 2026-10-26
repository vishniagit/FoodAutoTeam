'use client';
import Link from 'next/link';
import {useEffect,useRef,useState,type KeyboardEvent,type ReactNode} from 'react';
import {ArrowLeft,ChevronRight,Ellipsis,Check} from 'lucide-react';
import {getPageGuide,pageBreadcrumbs} from '../lib/pageGuides';
import styles from './PageTools.module.css';
import {InstructionLink} from './InstructionLink';
import {useModuleVisibility} from './ModuleVisibilityContext';

export function PageTools({path,permissions}:{path:string;permissions:string[]}){
 const {visible}=useModuleVisibility();
 const crumbs=pageBreadcrumbs(path,permissions).map(crumb=>({...crumb,href:crumb.href&&visible(crumb.href)?crumb.href:undefined})),parent=[...crumbs].reverse().find(crumb=>crumb.href);
 if(path.split('?')[0]==='/')return null;
 return <div className={styles.tools}><nav className={styles.breadcrumbs} aria-label="Путь к странице"><ol>{crumbs.map((crumb,index)=><li key={index}>{index>0&&<ChevronRight size={13} aria-hidden="true"/>}{crumb.href?<Link className="fat-link" href={crumb.href}>{crumb.label}</Link>:<span aria-current={index===crumbs.length-1?'page':undefined}>{crumb.label}</span>}</li>)}</ol></nav>{parent&&<nav className={styles.back} aria-label="Назад к разделу"><Link href={parent.href!}><ArrowLeft size={14} aria-hidden="true"/>{parent.label}</Link></nav>}</div>;
}
/** Page help and presentation controls live beside the heading, not above it. */
export function PageOptions({path,compact,onCompact,children}:{path:string;compact:boolean;onCompact:(value:boolean)=>void;children?:ReactNode}){
 const guide=getPageGuide(path);
 const [helpOpen,setHelpOpen]=useState(false);
 const tools=useRef<HTMLDivElement>(null);
 useEffect(()=>{
  const container=tools.current;if(!container)return;
  const menus=Array.from(container.querySelectorAll('details'));
  const place=()=>{for(const menu of menus){if(!menu.open)continue;const panel=menu.querySelector<HTMLElement>('[data-page-popover]');if(!panel)continue;
   panel.style.transform='';const rect=panel.getBoundingClientRect();
   const shift=rect.right>window.innerWidth-16?window.innerWidth-16-rect.right:rect.left<16?16-rect.left:0;
   panel.style.transform=`translateX(${shift}px)`;
   panel.style.maxHeight=`${Math.max(80,window.innerHeight-rect.top-16)}px`;
  }};
  const dismiss=(event:PointerEvent)=>{if(event.target instanceof Node&&!container.contains(event.target))menus.forEach(menu=>{menu.open=false;});};
  container.addEventListener('toggle',place,true);window.addEventListener('resize',place);window.addEventListener('scroll',place,true);document.addEventListener('pointerdown',dismiss);
  return ()=>{container.removeEventListener('toggle',place,true);window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true);document.removeEventListener('pointerdown',dismiss);};
 },[]);
 useEffect(()=>{tools.current?.querySelectorAll('details').forEach(menu=>{menu.open=false;});},[path]);
 const escape=(event:KeyboardEvent<HTMLDetailsElement>)=>{if(event.key==='Escape'){event.currentTarget.open=false;event.currentTarget.querySelector('summary')?.focus();event.stopPropagation();}};
 return <div className={styles.actions} ref={tools}><details className={styles.dropdown} onKeyDown={escape}><summary aria-label="Меню страницы"><Ellipsis size={20} aria-hidden="true"/></summary><div className={styles.popover} data-page-popover>
  {children&&<div className={styles.extras} onClick={event=>{if((event.target as HTMLElement).closest('a,button'))event.currentTarget.closest('details')?.removeAttribute('open')}}>{children}</div>}
  <details className={styles.help} onToggle={event=>setHelpOpen(event.currentTarget.open)}><summary>Как работать</summary><strong>{guide.title}</strong><p>{guide.purpose}</p><ol className={styles.steps}>{guide.steps.map(step=><li key={step}>{step}</li>)}</ol>{helpOpen&&<InstructionLink path={path}/>}</details>
  <strong>Плотность интерфейса</strong><div className={styles.options} role="group" aria-label="Плотность интерфейса">{[{value:false,label:'Просторный'},{value:true,label:'Компактный'}].map(option=><button type="button" className="fat-control" key={option.label} aria-pressed={compact===option.value} onClick={()=>onCompact(option.value)}><span>{option.label}</span>{compact===option.value&&<Check size={16} aria-hidden="true"/>}</button>)}</div><small className={styles.note}>Выбор сохраняется в этом браузере.</small>
 </div></details></div>;
}
