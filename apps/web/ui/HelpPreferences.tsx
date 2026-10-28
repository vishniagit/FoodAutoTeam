'use client';
import {useEffect,useId,useSyncExternalStore} from 'react';
import {readHoverHelp,setHoverHelp,subscribeHoverHelp} from '../lib/helpPreferences';
import {useToast} from './Toast';
import styles from './HelpPreferences.module.css';

export function HoverHelpToggle(){
 const enabled=useSyncExternalStore(subscribeHoverHelp,readHoverHelp,()=>true),description=useId();
 return <div className={styles.preference}><label className="fat-check"><input type="checkbox" checked={enabled} aria-describedby={description} aria-keyshortcuts="Control+Alt+H" onChange={event=>setHoverHelp(event.target.checked)}/><span>Подсказки при наведении</span></label><p id={description} className={styles.description}>Пояснения при задержке курсора над элементом. Справка по нажатию на ⓘ доступна всегда.</p></div>;
}
export function HelpSettings(){
 const title=useId();
 return <section id="interface-settings" className="fat-panel" aria-labelledby={title}><h2 id={title}>Настройки интерфейса</h2><HoverHelpToggle/><p className={styles.note}><kbd>Ctrl + Alt + H</kbd> — включить или выключить подсказки. Выбор сохраняется в этом браузере.</p></section>;
}
/** Mounted once in the workspace, inside the shared toast region. */
export function HelpShortcuts(){
 const toast=useToast();
 useEffect(()=>{
  const key=(event:KeyboardEvent)=>{
   if(event.defaultPrevented||event.repeat||event.isComposing||!event.ctrlKey||!event.altKey||event.metaKey||event.shiftKey||!(event.code==='KeyH'||event.key.toLowerCase()==='h'))return;
   if(event.target instanceof Element&&event.target.closest('textarea,select,[role="textbox"],[contenteditable]:not([contenteditable="false"]),input:not([type="checkbox"]):not([type="radio"]):not([type="button"]):not([type="submit"])'))return;
   event.preventDefault();const enabled=!readHoverHelp();setHoverHelp(enabled);
   toast({text:enabled?'Подсказки при наведении включены':'Подсказки при наведении выключены',tone:'info'});
  };
  window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);
 },[toast]);
 return null;
}
