'use client';
import type {User} from '../lib/types';
import {ToolDirectory} from '../features/workspace/ToolDirectory';
import Link from 'next/link';
import {useEffect,useRef,type KeyboardEvent} from 'react';
import {ChevronRight,CircleHelp,SlidersHorizontal,Check} from 'lucide-react';
import {getPageGuide,pageBreadcrumbs} from '../lib/pageGuides';
import styles from './PageTools.module.css';

export function PageTools({path,permissions,compact,onCompact,user}:{path:string;permissions:string[];compact:boolean;onCompact:(value:boolean)=>void;user?:User}){
 const guide=getPageGuide(path),crumbs=pageBreadcrumbs(path,permissions);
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
 return <div className={styles.tools} ref={tools}>
  <nav className={styles.breadcrumbs} aria-label="Путь к странице"><ol>{crumbs.map((crumb,index)=><li key={index}>{index>0&&<ChevronRight size={13} aria-hidden="true"/>}{crumb.href?<Link className="fat-link" href={crumb.href}>{crumb.label}</Link>:<span aria-current={index===crumbs.length-1?'page':undefined}>{crumb.label}</span>}</li>)}</ol></nav>
  <div className={styles.actions}>
   {user&&<ToolDirectory user={user}/>}
   <details className={styles.dropdown} name="workspace-page-tools" onKeyDown={escape}><summary aria-label="Как работать"><CircleHelp size={16} aria-hidden="true"/><span>Как работать</span></summary><div className={styles.popover} data-page-popover><strong>{guide.title}</strong><p>{guide.purpose}</p><ol className={styles.steps}>{guide.steps.map((step,index)=><li key={step}><span>{index+1}</span><div>{step}</div></li>)}</ol></div></details>
   <details className={styles.dropdown} name="workspace-page-tools" onKeyDown={escape}><summary aria-label="Вид"><SlidersHorizontal size={16} aria-hidden="true"/><span>Вид</span></summary><div className={styles.popover} data-page-popover><strong>Плотность интерфейса</strong><p>Выберите удобный размер карточек и таблиц.</p><div className={styles.options} role="group" aria-label="Плотность интерфейса">{[{value:false,label:'Просторный',note:'Больше воздуха между данными'},{value:true,label:'Компактный',note:'Больше данных на одном экране'}].map(option=><button type="button" className="fat-control" key={option.label} aria-pressed={compact===option.value} onClick={()=>onCompact(option.value)}><span><strong>{option.label}</strong><small>{option.note}</small></span>{compact===option.value&&<Check size={16} aria-hidden="true"/>}</button>)}</div><small className={styles.note}>Выбор сохраняется в этом браузере.</small></div></details>
  </div>
 </div>;
}
