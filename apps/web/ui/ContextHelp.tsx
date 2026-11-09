'use client';
import {Children,createContext,isValidElement,useCallback,useContext,useEffect,useId,useLayoutEffect,useRef,useState,type ReactNode,type ComponentPropsWithRef} from 'react';
import {createPortal} from 'react-dom';
import {useQuery} from '@tanstack/react-query';
import {Info,ArrowLeft,X} from 'lucide-react';
import {loadKnowledge} from '../lib/knowledge';
import {knowledgeSectionHref} from '../lib/knowledgeLinks';
import {helpValue,resolveHelp,type HelpDefinition,type HelpReference} from '../lib/contextHelp';
import {useDensity} from './Density';
import styles from './ContextHelp.module.css';

type OpenHelp={id:string;definition:HelpDefinition;context?:HelpReference['context'];trigger:HTMLButtonElement};
type HelpOwner={activeId?:string;open:(help:OpenHelp)=>void;dismiss:(id?:string,restoreFocus?:boolean)=>void;refresh:(id:string,definition:HelpDefinition,context?:HelpReference['context'])=>void};
const HelpOwnerContext=createContext<HelpOwner|null>(null);
const focusable='a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex="0"]';
function useSmallScreen(){
 const [small,setSmall]=useState(false);
 useEffect(()=>{if(typeof window.matchMedia!=='function')return;const query=window.matchMedia('(max-width: 1279px)');const update=()=>setSmall(query.matches);update();query.addEventListener('change',update);return()=>query.removeEventListener('change',update)},[]);
 return small;
}
/** Owns help in the current page or modal. Children stay mounted, retaining unsaved forms. */
export function HelpScope({children,modal=false}:{children:ReactNode;modal?:boolean}){
 const [active,setActive]=useState<OpenHelp|null>(null),small=useSmallScreen();
 const root=useRef<HTMLDivElement>(null),restore=useRef<HTMLButtonElement|null>(null);
 const dismiss=useCallback((id?:string,restoreFocus=true)=>{setActive(current=>{
  if(!current||(id&&id!==current.id))return current;
  restore.current=restoreFocus?current.trigger:null;
  return null;
 })},[]);
 const open=useCallback((next:OpenHelp)=>setActive(current=>{if(current?.id===next.id){restore.current=current.trigger;return null}return next}),[]);
 const refresh=useCallback((id:string,definition:HelpDefinition,context?:HelpReference['context'])=>setActive(current=>current?.id===id&&JSON.stringify([current.definition,current.context])!==JSON.stringify([definition,context])?{...current,definition,context}:current),[]);
 useLayoutEffect(()=>{if(!active&&restore.current){if(restore.current.isConnected)restore.current.focus({preventScroll:true});restore.current=null}},[active]);
 useEffect(()=>{
  if(!active||modal)return;
  // A page's help must not intercept Escape or focus in a newly opened modal.
  const focus=(event:FocusEvent)=>{const target=event.target;if(target instanceof Element&&target.closest('[role="dialog"][aria-modal="true"]')&&!root.current?.contains(target))dismiss(undefined,false)};
  document.addEventListener('focusin',focus);return()=>document.removeEventListener('focusin',focus);
 },[active,modal,dismiss]);
 return <HelpOwnerContext.Provider value={{activeId:active?.id,open,dismiss,refresh}}><div ref={root} className={styles.scope} data-help-scope={modal?'modal':'page'} data-help-open={!!active}>
  <div className={styles.content} inert={!!active&&small}>{children}</div>
  {active&&<HelpWindow {...active} close={()=>dismiss()} fullscreen={small} modalOwner={modal}/>}
 </div></HelpOwnerContext.Provider>;
}
export function HelpLabel({help,children}:{help:HelpReference;children:ReactNode}){
 return <span className={styles.label}>{children}<ContextHelp help={help}/></span>;
}
/** Keep the info button outside the label, so the input keeps its native name and activation. */
export function HelpField({help,children,...props}:ComponentPropsWithRef<'label'>&{help:HelpReference}){
 const parts=Children.toArray(children),control=parts.findIndex(child=>isValidElement(child)&&['input','textarea','select'].includes(String(child.type)));
 return <div className={styles.field} data-help-anchor><label {...props}>{control>0?<><span className={styles.fieldCaption}>{parts.slice(0,control)}</span>{parts.slice(control)}</>:control===0?<>{parts[0]}<span className={styles.fieldCaption}>{parts.slice(1)}</span></>:<><span className={styles.fieldCaption}>{parts[0]}</span>{parts.slice(1)}</>}</label><span className={styles.fieldInfo}><ContextHelp help={help}/></span></div>;
}
/** An existing card action and its help remain separate controls. */
export function HelpAction({help,children}:{help:HelpReference;children:ReactNode}){
 return <div className={styles.action} data-help-anchor>{children}<span className={styles.actionInfo}><ContextHelp help={help}/></span></div>;
}
/** Keep the heading's accessible name separate from its interactive help control. */
export function HelpHeading({as:Heading='h2',help,children,...props}:ComponentPropsWithRef<'h2'>&{as?:'h2'|'h3';help:HelpReference}){
 const labelId=useId();
 return <Heading {...props} aria-labelledby={props['aria-labelledby']??labelId}><span id={labelId}>{children}</span><ContextHelp help={help}/></Heading>;
}
/** Only an explicit activation opens help: pointer hover, Tab and touch hold never do. */
export function ContextHelp({help,definition}:{help?:HelpReference;definition?:HelpDefinition}){
 const resolved=help?resolveHelp(help):definition;
 const id=useId(),trigger=useRef<HTMLButtonElement>(null),owner=useContext(HelpOwnerContext);
 const [standalone,setStandalone]=useState<OpenHelp|null>(null);
 const dismiss=owner?.dismiss,refresh=owner?.refresh;
 useEffect(()=>{if(resolved)refresh?.(id,resolved,help?.context)},[refresh,id,resolved,help?.context]);
 useEffect(()=>()=>{dismiss?.(id,false)},[dismiss,id]);
 if(!resolved)return null;
 const visible=owner?owner.activeId===id:!!standalone;
 const close=()=>{setStandalone(null);trigger.current?.focus({preventScroll:true})};
 return <><button ref={trigger} type="button" className={styles.trigger} data-context-help={help?.id??'page'} aria-label={'Пояснение: '+resolved.title} aria-haspopup="dialog" aria-expanded={visible} aria-controls={visible?id:undefined} aria-keyshortcuts="Shift+F1" onClick={event=>{
  event.stopPropagation();if(!trigger.current)return;
  const next={id,definition:resolved,context:help?.context,trigger:trigger.current};
  if(owner)owner.open(next);else setStandalone(current=>current?null:next);
 }}><Info size={16} aria-hidden="true"/></button>{standalone&&createPortal(<HelpWindow {...standalone} definition={resolved} context={help?.context} close={close} fullscreen modalOwner={false}/>,document.body)}</>;
}
function HelpWindow({id,definition,context,close,fullscreen,modalOwner}:{id:string;definition:HelpDefinition;context?:HelpReference['context'];close:()=>void;fullscreen:boolean;modalOwner:boolean;trigger:HTMLButtonElement}){
 const panel=useRef<HTMLElement>(null),closeRef=useRef<HTMLButtonElement>(null);
 const density=useDensity();
 const query=useQuery({queryKey:['knowledge'],queryFn:loadKnowledge,staleTime:60000});
 const href=knowledgeSectionHref(definition.knowledge,query.data?.items??[]);
 useLayoutEffect(()=>{closeRef.current?.focus({preventScroll:true})},[id,fullscreen]);
 useEffect(()=>{
  const key=(event:KeyboardEvent)=>{
   if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();close();return}
   if(event.key==='F1'&&event.shiftKey){event.preventDefault();panel.current?.querySelector<HTMLAnchorElement>('a[data-help-detail]')?.click();return}
   if(event.key==='Tab'&&fullscreen){
    const controls=Array.from(panel.current?.querySelectorAll<HTMLElement>(focusable)??[]),first=controls[0],last=controls.at(-1);
    if(event.shiftKey&&(document.activeElement===first||!panel.current?.contains(document.activeElement))){event.preventDefault();last?.focus()}
    else if(!event.shiftKey&&(document.activeElement===last||!panel.current?.contains(document.activeElement))){event.preventDefault();first?.focus()}
   }
  };
  document.addEventListener('keydown',key,true);return()=>document.removeEventListener('keydown',key,true);
 },[fullscreen,close]);
 useEffect(()=>{
  if(!fullscreen)return;
  const overflow=document.body.style.overflow;document.body.style.overflow='hidden';
  return()=>{document.body.style.overflow=overflow};
 },[fullscreen]);
 return <aside ref={panel} id={id} role="dialog" aria-modal={fullscreen?'true':'false'} aria-labelledby={id+'-title'} aria-describedby={id+'-description'} className={'fat '+styles.dialog} data-density={density} data-help-fullscreen={fullscreen} data-help-modal-owner={modalOwner}>
  <div className={styles.panelHead}><span className={styles.eyebrow}>Справка</span><button ref={closeRef} type="button" className={styles.close} aria-label="Закрыть пояснение" onClick={close}>{fullscreen?<><ArrowLeft size={18} aria-hidden="true"/>Назад</>:<X size={20} aria-hidden="true"/>}</button></div>
  <h2 id={id+'-title'}>{definition.title}</h2><p id={id+'-description'}>{definition.description}</p>
  {(context?.calculation||definition.formula)&&<p className={styles.calculation}>{context?.calculation??definition.formula}</p>}
  {context&&'value' in context&&<p>Результат: {helpValue(context)}.</p>}
  {context?.since&&<p className={styles.meta}>Период данных: {context.since}{context.until?' — '+context.until:''}.</p>}
  {(context?.provider||context?.source)&&<p className={styles.meta}>{[context.provider,context.source].filter(Boolean).join(' · ')}</p>}
  <p className={styles.caveat}>{definition.caveat}</p>
  {context?.complete===false&&<p className={styles.caveat}>Данные загружены не полностью; результат предварительный.</p>}
  {context?.warnings?.filter(Boolean).map((warning,index)=><p className={styles.caveat} key={index}>{warning}</p>)}
  {context?.rounding&&<p className={styles.meta}>Карточка может округлять сумму; расшифровка сохраняет точность полученных данных.</p>}
  <div className={styles.footer}>{href?<a data-help-detail href={href} target="_blank" rel="noopener noreferrer">Подробнее<span className="fat-sr"> — в новой вкладке</span></a>:<span role="status" className={styles.meta}>{query.isPending?'Проверяем статью…':query.isError?'Статья временно недоступна':'Раздел статьи недоступен'}</span>}<kbd>Shift+F1</kbd></div>
 </aside>;
}
