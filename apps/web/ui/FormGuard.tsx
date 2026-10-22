'use client';
import {createContext,useCallback,useContext,useEffect,useLayoutEffect,useRef,useState,type FormEvent,type FormHTMLAttributes,type ReactNode} from 'react';
import {Button,Dialog} from './index';
import styles from './FormGuard.module.css';

type Check=()=>boolean;
const DialogGuard=createContext<((check:Check)=>()=>void)|null>(null);
const FormClose=createContext<Check>(()=>true);

/** Explicit opt-in: read-only dialogs and unrelated controls keep their own behaviour. */
export function GuardedDialog({onOpenChange,children,...props}:Parameters<typeof Dialog>[0]){
 const checks=useRef(new Set<Check>());
 const register=useCallback((check:Check)=>{checks.current.add(check);return()=>{checks.current.delete(check)}},[]);
 return <Dialog {...props} onOpenChange={open=>{if(open||[...checks.current].every(check=>check()))onOpenChange(open)}}>
  <DialogGuard.Provider value={register}>{children}</DialogGuard.Provider>
 </Dialog>;
}

export function useFormGuard(draft:unknown,busy:boolean,clean=false,uncertain=false){
 const serialized=JSON.stringify(draft),[initial]=useState(serialized),register=useContext(DialogGuard);
 const dirty=!clean&&serialized!==initial;
 const check=useCallback(()=>!busy&&(!dirty&&!uncertain||window.confirm(uncertain
  ?'Результат сохранения неизвестен. Перед новой записью проверьте список. Закрыть окно?'
  :'Закрыть без сохранения изменений?')),[busy,dirty,uncertain]);
 useLayoutEffect(()=>register?.(check),[register,check]);
 useEffect(()=>{
  if(!dirty&&!busy&&!uncertain)return;
  const unload=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue=''};
  window.addEventListener('beforeunload',unload);
  // Navigation API also covers browser Back and programmatic Next transitions.
  const navigation=(window as Window&{navigation?:EventTarget}).navigation;
  let approvedLink:string|undefined;
  const navigate=(event:Event)=>{
   const e=event as Event&{destination?:{sameDocument:boolean;url:string};hashChange?:boolean};
   if(approvedLink===e.destination?.url){approvedLink=undefined;return}
   if(e.cancelable&&e.destination?.sameDocument&&!e.hashChange&&!check())e.preventDefault();
  };
  const click=(event:MouseEvent)=>{
   if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
   const a=(event.target as Element)?.closest?.('a[href]') as HTMLAnchorElement|null;
   if(!a||a.target==='_blank'||a.hasAttribute('download'))return;
   const target=new URL(a.href,location.href),here=new URL(location.href);
   if(target.pathname===here.pathname&&target.search===here.search)return;
   if(!check()){event.preventDefault();event.stopPropagation()}
   else approvedLink=target.href;
  };
  if(navigation)navigation.addEventListener('navigate',navigate);
  // Block links before Next changes its rendered route; cancelling only the
  // Navigation API event can leave history and the visible editor out of sync.
  document.addEventListener('click',click,true);
  return()=>{window.removeEventListener('beforeunload',unload);navigation?.removeEventListener('navigate',navigate);document.removeEventListener('click',click,true)};
 },[dirty,busy,uncertain,check]);
 return check;
}

function uncertainError(error:Error|null|undefined){const status=(error as {status?:number}|null)?.status;return !!error&&(!status||status===408||status>=500)}
type Props=Omit<FormHTMLAttributes<HTMLFormElement>,'onSubmit'> & {
 draft:unknown;busy:boolean;error?:Error|null;unsafeCreate?:boolean;uncertainResult?:boolean;reviewHref?:string;clean?:boolean;
 onSubmit:(event:FormEvent<HTMLFormElement>)=>unknown|Promise<unknown>;children:ReactNode;
};
export function GuardedForm({draft,busy,error,unsafeCreate=false,uncertainResult=false,reviewHref,clean=false,onSubmit,children,...props}:Props){
 const lock=useRef(false),[submitting,setSubmitting]=useState(false);
 const uncertain=unsafeCreate&&uncertainError(error),pending=busy||submitting;
 const check=useFormGuard(draft,pending,clean,uncertain||uncertainResult);
 const submit=async(event:FormEvent<HTMLFormElement>)=>{
  event.preventDefault();if(lock.current||pending||uncertain)return;
  lock.current=true;setSubmitting(true);
  try{await onSubmit(event)}catch{/* The mutation keeps the error and draft in the editor. */}
  finally{lock.current=false;setSubmitting(false)}
 };
 const conflict=(error as {status?:number}|null)?.status===409;
 return <FormClose.Provider value={check}><form {...props} aria-busy={pending} onSubmit={event=>void submit(event)}>
  <fieldset className={styles.fields} disabled={pending||uncertain}>{children}</fieldset>
  {pending&&<p className={styles.status} role="status">Сохранение или обработка данных…</p>}
  {(conflict||uncertain)&&<div className={styles.review} role="status">
   <p>{uncertain?'Сервер мог сохранить запись. Повторная отправка остановлена: проверьте список, прежде чем создавать новую запись.'
    :'Запись изменилась или операция конфликтует с текущими данными. Ваши правки сохранены в этом окне; исходная версия не заменялась.'}</p>
   {reviewHref&&<a className="fat-button fat-button-secondary" href={reviewHref} target="_blank" rel="noopener noreferrer">Просмотреть актуальные данные</a>}
  </div>}
 </form></FormClose.Provider>;
}

export function CancelChanges({onCancel}:{onCancel:()=>void}){const check=useContext(FormClose);return <Button type="button" variant="secondary" onClick={()=>{if(check())onCancel()}}>Отмена</Button>}
