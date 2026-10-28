'use client';
import {createContext,useCallback,useContext,useRef,useState,type ReactNode} from 'react';
import {Button,Dialog} from './index';
import styles from './Confirm.module.css';

export type ConfirmOptions={title:string;description?:string;confirmLabel?:string;cancelLabel?:string;danger?:boolean};
type Ask=(options:ConfirmOptions|string)=>Promise<boolean>;
const ConfirmContext=createContext<Ask|null>(null);
const normalize=(options:ConfirmOptions|string):ConfirmOptions=>typeof options==='string'?{title:options}:options;

/** One themed confirmation dialog for the whole shell instead of the browser's blocking confirm(). */
export function ConfirmProvider({children}:{children:ReactNode}){
 const [current,setCurrent]=useState<ConfirmOptions|null>(null),answer=useRef<((value:boolean)=>void)|null>(null);
 const settle=useCallback((value:boolean)=>{answer.current?.(value);answer.current=null;setCurrent(null);},[]);
 const ask=useCallback<Ask>(options=>new Promise<boolean>(resolve=>{answer.current?.(false);answer.current=resolve;setCurrent(normalize(options));}),[]);
 return <ConfirmContext.Provider value={ask}>{children}
  <Dialog open={!!current} onOpenChange={open=>{if(!open)settle(false);}} title={current?.title??''}>
   {current?.description&&<p className={styles.text}>{current.description}</p>}
   <div className={styles.actions}><Button variant="secondary" onClick={()=>settle(false)}>{current?.cancelLabel??'Отмена'}</Button><Button variant={current?.danger?'danger':'primary'} autoFocus onClick={()=>settle(true)}>{current?.confirmLabel??'Продолжить'}</Button></div>
  </Dialog>
 </ConfirmContext.Provider>;
}

/** Outside the shell (isolated tests, standalone pages) the browser dialog answers. */
export function useConfirm():Ask{
 const ask=useContext(ConfirmContext);
 return useCallback<Ask>(options=>{if(ask)return ask(options);const o=normalize(options);return Promise.resolve(window.confirm(o.description?o.title+'\n\n'+o.description:o.title));},[ask]);
}
