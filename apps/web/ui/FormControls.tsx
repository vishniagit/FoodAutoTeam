'use client';
import {useEffect,useId,useRef,type InputHTMLAttributes,type KeyboardEvent,type ReactNode,type SelectHTMLAttributes} from 'react';
import {CalendarDays,ChevronDown,Clock} from 'lucide-react';
import styles from './FormControls.module.css';
import {HelpField} from './ContextHelp';
import type {HelpReference} from '../lib/contextHelp';

/** A labelled native select with the app's arrow; sizes and radii come from the shell rules. */
export function Select({label,hideLabel,className,children,id,help,...props}:SelectHTMLAttributes<HTMLSelectElement>&{label:string;hideLabel?:boolean;help?:HelpReference}){
 const auto=useId(),sid=id??auto;
 const fields=[<span key="label" className={hideLabel&&!help?'fat-sr':undefined}>{label}</span>,<span key="control" className={`fat-select ${styles.control}`}><select id={sid} {...props}>{children}</select><ChevronDown size={14} aria-hidden="true"/></span>];
 const fieldClass=`fat-field ${styles.field}${className?' '+className:''}`;
 return help?<HelpField help={help} className={fieldClass} htmlFor={sid}>{fields}</HelpField>:<label className={fieldClass} htmlFor={sid}>{fields}</label>;
}

/** A labelled native date or time input; the browser picker stays, the icon is ours. */
export function DateInput({label,hideLabel,className,type='date',id,help,...props}:Omit<InputHTMLAttributes<HTMLInputElement>,'type'>&{label:string;hideLabel?:boolean;type?:'date'|'time'|'datetime-local'|'month';help?:HelpReference}){
 const auto=useId(),iid=id??auto,Icon=type==='time'?Clock:CalendarDays;
 const fields=[<span key="label" className={hideLabel&&!help?'fat-sr':undefined}>{label}</span>,<span key="control" className={`fat-select fat-date ${styles.control} ${styles.date}`}><input id={iid} type={type} {...props}/><Icon size={14} aria-hidden="true"/></span>];
 const fieldClass=`fat-field ${styles.field}${className?' '+className:''}`;
 return help?<HelpField help={help} className={fieldClass} htmlFor={iid}>{fields}</HelpField>:<label className={fieldClass} htmlFor={iid}>{fields}</label>;
}

export type ActionMenuItem={key:string;label:ReactNode;onSelect:()=>void;disabled?:boolean};

/** A button that opens a list of actions; replaces a bare <select> used as a command. */
export function ActionMenu({label,items,variant='secondary',small=true,className,align='end',ariaLabel,disabled=false}:{label:ReactNode;items:ActionMenuItem[];variant?:'primary'|'secondary'|'ghost';small?:boolean;className?:string;align?:'start'|'end';ariaLabel?:string;disabled?:boolean}){
 const ref=useRef<HTMLDetailsElement>(null);
 useEffect(()=>{
  const menu=ref.current;if(!menu)return;
  if(disabled)menu.open=false;
  const place=()=>{
   if(!menu.open)return;
   const panel=menu.querySelector<HTMLElement>('[role=menu]');if(!panel)return;
   const anchor=menu.querySelector('summary')!.getBoundingClientRect();
   panel.style.position='fixed';panel.style.right='auto';panel.style.width=`${Math.min(240,window.innerWidth-24)}px`;panel.style.minWidth='0';
   panel.style.maxHeight=`${Math.max(44,window.innerHeight-24)}px`;panel.style.overflowY='auto';
   const bounds=panel.getBoundingClientRect();
   panel.style.left=`${Math.max(12,Math.min(window.innerWidth-bounds.width-12,align==='end'?anchor.right-bounds.width:anchor.left))}px`;
   panel.style.top=`${Math.max(12,Math.min(window.innerHeight-bounds.height-12,anchor.bottom+bounds.height+6<=window.innerHeight-12?anchor.bottom+6:anchor.top-bounds.height-6))}px`;
  };
  const dismiss=(event:PointerEvent)=>{if(event.target instanceof Node&&!menu.contains(event.target))menu.open=false;};
  document.addEventListener('pointerdown',dismiss);menu.addEventListener('toggle',place);window.addEventListener('resize',place);window.addEventListener('scroll',place,true);
  return ()=>{document.removeEventListener('pointerdown',dismiss);menu.removeEventListener('toggle',place);window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true);};
 },[align,disabled]);
 const escape=(event:KeyboardEvent<HTMLDetailsElement>)=>{if(event.key==='Escape'){event.currentTarget.open=false;event.currentTarget.querySelector('summary')?.focus();event.stopPropagation();}};
 return <details ref={ref} className={`fat-action-menu ${styles.menu}${className?' '+className:''}`} data-align={align} onKeyDown={escape}>
  <summary className={`fat-button fat-button-${variant}${small?' fat-button-small':''}`} role="button" aria-label={ariaLabel} aria-disabled={disabled||undefined} aria-haspopup="menu" onClick={event=>{if(disabled)event.preventDefault();}} onKeyDown={event=>{if(!disabled&&event.key==='ArrowDown'){event.preventDefault();ref.current!.open=true;ref.current!.querySelector<HTMLButtonElement>('[role=menuitem]:not(:disabled)')?.focus();}}}>{label}<ChevronDown size={14} aria-hidden="true"/></summary>
  <div className={`fat-action-menu-panel ${styles.panel}`} role="menu" onKeyDown={event=>{const buttons=Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));const index=buttons.indexOf(document.activeElement as HTMLButtonElement);const offset=event.key==='ArrowDown'?1:event.key==='ArrowUp'?-1:0;if(offset&&buttons.length){event.preventDefault();buttons[(index+offset+buttons.length)%buttons.length]?.focus();}}}>{items.map(item=><button key={item.key} type="button" role="menuitem" disabled={disabled||item.disabled} onClick={()=>{item.onSelect();if(ref.current){ref.current.open=false;ref.current.querySelector('summary')?.focus();}}}>{item.label}</button>)}</div>
 </details>;
}
