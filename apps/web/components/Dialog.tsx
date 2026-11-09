'use client';
import {useId,useLayoutEffect,useRef,type ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {X} from 'lucide-react';
import {useDensity} from '../ui/Density';
import {HelpScope} from '../ui/ContextHelp';
import styles from '../ui/DialogFrame.module.css';

let opened=0;
let originalOverflow='';
let originalInert=false;
export function Dialog({title,onClose,children,busy=false,closeLabel='Закрыть окно',className=''}:{title:string;onClose:()=>void;children:ReactNode;busy?:boolean;closeLabel?:string;className?:string}) {
  const ref=useRef<HTMLDivElement>(null),heading=useId(),density=useDensity();
  useLayoutEffect(()=>{
    const previous=document.activeElement as HTMLElement|null;
    const background=document.querySelector<HTMLElement>('.fat-shell,.shell');
    const earlier=Array.from(document.querySelectorAll<HTMLElement>('[role="dialog"]')).filter(dialog=>dialog!==ref.current&&!dialog.inert);
    earlier.forEach(dialog=>{dialog.inert=true;});
    if(opened++===0){originalOverflow=document.body.style.overflow;originalInert=background?.inert??false;document.body.style.overflow='hidden';if(background)background.inert=true;}
    const viewport=window.visualViewport;
    const resize=()=>{if(viewport)ref.current?.style.setProperty('--dialog-viewport-height',viewport.height+'px');};
    resize();viewport?.addEventListener('resize',resize);
    ref.current?.focus({preventScroll:true});
    return()=>{viewport?.removeEventListener('resize',resize);earlier.forEach(dialog=>{if(dialog.isConnected)dialog.inert=false;});if(--opened===0){document.body.style.overflow=originalOverflow;if(background)background.inert=originalInert;}if(previous?.isConnected&&!previous.closest('[inert]'))previous.focus({preventScroll:true});};
  },[]);
  return createPortal(<div className="modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget&&!busy)onClose();}}><div ref={ref} tabIndex={-1} className={'modal feature-modal adaptive-dialog '+styles.legacy+' '+className} data-density={density} role="dialog" aria-modal="true" aria-labelledby={heading} aria-busy={busy} onKeyDown={e=>{
    if(e.key==='Escape'){e.preventDefault();e.stopPropagation();if(!busy)onClose();return;}
    if(e.key!=='Tab')return;
    const fields=Array.from(e.currentTarget.querySelectorAll<HTMLElement>('input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),button:not([disabled]),a[href],[tabindex="0"]')).filter(field=>!field.closest('[hidden],[inert]'));
    const first=fields[0],last=fields[fields.length-1];
    if(!first){e.preventDefault();return;}
    if(e.shiftKey&&(document.activeElement===first||document.activeElement===ref.current)){e.preventDefault();last.focus();}
    else if(!e.shiftKey&&(document.activeElement===last||document.activeElement===ref.current)){e.preventDefault();first.focus();}
  }}><HelpScope modal><div className="modal-title"><h2 id={heading} data-ui="dialog-title">{title}</h2><button className="fat-icon-button" type="button" aria-label={closeLabel} disabled={busy} onClick={onClose}><X size={20}/></button></div><div className="adaptive-dialog-body">{children}</div></HelpScope></div></div>,document.body);
}
