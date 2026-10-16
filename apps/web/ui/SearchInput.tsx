'use client';
import {useRef,type InputHTMLAttributes} from 'react';
import {Search,X} from 'lucide-react';

export function SearchInput({label,value,onValueChange,onClear,className='',...props}:Omit<InputHTMLAttributes<HTMLInputElement>,'value'|'onChange'|'defaultValue'>&{label:string;value:string;onValueChange:(value:string)=>void;onClear?:()=>void}){
 const ref=useRef<HTMLInputElement>(null);
 const clear=()=>{if(props.disabled||props.readOnly)return;onValueChange('');onClear?.();ref.current?.focus();};
 return <div className={'fat-search-field '+className}><Search size={17} aria-hidden="true"/><input {...props} ref={ref} aria-label={label} value={value} onChange={event=>onValueChange(event.target.value)} onKeyDown={event=>{props.onKeyDown?.(event);if(!event.defaultPrevented&&event.key==='Escape'&&value&&!props.disabled&&!props.readOnly){event.preventDefault();event.stopPropagation();clear();}}}/>{value&&<button type="button" className="fat-search-clear" aria-label={'Очистить поиск: '+label} onClick={clear} disabled={props.disabled||props.readOnly}><X size={15} aria-hidden="true"/></button>}</div>;
}
