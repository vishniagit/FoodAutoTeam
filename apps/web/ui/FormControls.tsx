'use client';
import {useEffect,useId,useRef,type InputHTMLAttributes,type KeyboardEvent,type ReactNode,type SelectHTMLAttributes} from 'react';
import {CalendarDays,ChevronDown,Clock} from 'lucide-react';

/** A labelled native select with the app's arrow; sizes and radii come from the shell rules. */
export function Select({label,hideLabel,className,children,id,...props}:SelectHTMLAttributes<HTMLSelectElement>&{label:string;hideLabel?:boolean}){
 const auto=useId(),sid=id??auto;
 return <label className={className?`fat-field ${className}`:'fat-field'} htmlFor={sid}><span className={hideLabel?'fat-sr':undefined}>{label}</span><span className="fat-select"><select id={sid} {...props}>{children}</select><ChevronDown size={14} aria-hidden="true"/></span></label>;
}

/** A labelled native date or time input; the browser picker stays, the icon is ours. */
export function DateInput({label,hideLabel,className,type='date',id,...props}:Omit<InputHTMLAttributes<HTMLInputElement>,'type'>&{label:string;hideLabel?:boolean;type?:'date'|'time'|'datetime-local'|'month'}){
 const auto=useId(),iid=id??auto,Icon=type==='time'?Clock:CalendarDays;
 return <label className={className?`fat-field ${className}`:'fat-field'} htmlFor={iid}><span className={hideLabel?'fat-sr':undefined}>{label}</span><span className="fat-select fat-date"><input id={iid} type={type} {...props}/><Icon size={14} aria-hidden="true"/></span></label>;
}

export type ActionMenuItem={key:string;label:ReactNode;onSelect:()=>void;disabled?:boolean};

/** A button that opens a list of actions; replaces a bare <select> used as a command. */
export function ActionMenu({label,items,variant='secondary',small=true,className,align='end'}:{label:ReactNode;items:ActionMenuItem[];variant?:'primary'|'secondary'|'ghost';small?:boolean;className?:string;align?:'start'|'end'}){
 const ref=useRef<HTMLDetailsElement>(null);
 useEffect(()=>{
  const menu=ref.current;if(!menu)return;
  const dismiss=(event:PointerEvent)=>{if(event.target instanceof Node&&!menu.contains(event.target))menu.open=false;};
  document.addEventListener('pointerdown',dismiss);
  return ()=>document.removeEventListener('pointerdown',dismiss);
 },[]);
 const escape=(event:KeyboardEvent<HTMLDetailsElement>)=>{if(event.key==='Escape'){event.currentTarget.open=false;event.currentTarget.querySelector('summary')?.focus();event.stopPropagation();}};
 return <details ref={ref} className={className?`fat-action-menu ${className}`:'fat-action-menu'} data-align={align} onKeyDown={escape}>
  <summary className={`fat-button fat-button-${variant}${small?' fat-button-small':''}`} role="button" aria-haspopup="menu">{label}<ChevronDown size={14} aria-hidden="true"/></summary>
  <div className="fat-action-menu-panel" role="menu">{items.map(item=><button key={item.key} type="button" role="menuitem" disabled={item.disabled} onClick={()=>{item.onSelect();if(ref.current)ref.current.open=false;}}>{item.label}</button>)}</div>
 </details>;
}
