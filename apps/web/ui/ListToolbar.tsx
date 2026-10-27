'use client';
import {Select} from './FormControls';
import {useRef,type ReactNode} from 'react';
import {Button} from './index';
import {SearchInput} from './SearchInput';
import styles from './ListToolbar.module.css';

/** Filters affect the current entity scope; the caller owns the reset policy. */
export function ListToolbar({label,placeholder,search,onSearch,view,onView,views,shown,total,initialView,reset,children,extraActive=false,viewLabel='Состояние'}:{
 label:string;placeholder:string;search:string;onSearch:(s:string)=>void;view:string;onView:(s:string)=>void;
 views:readonly (readonly [string,string,number])[];shown:number;total:number;initialView:string;reset:()=>void;
 children?:ReactNode;extraActive?:boolean;viewLabel?:string;
}){
 const container=useRef<HTMLDivElement>(null);
 const clear=()=>{reset();container.current?.querySelector('input')?.focus()};
 return <><div className={styles.toolbar} ref={container} data-ui="filters">
  <SearchInput type="search" label={label} placeholder={placeholder} value={search} onValueChange={onSearch} maxLength={160}/>
  <Select label={viewLabel} value={view} onChange={e=>onView(e.target.value)}>{views.map(([key,title,count])=><option key={key} value={key}>{title} · {count}</option>)}</Select>
  {children}{(!!search||view!==initialView||extraActive)&&<Button type="button" variant="secondary" onClick={clear}>Сбросить фильтры</Button>}
 </div><ListCount shown={shown} total={total}/></>;
}
export function ListCount({shown,total}:{shown:number;total:number}){return <p className={styles.count} role="status">Показано: {shown} из {total}</p>}
