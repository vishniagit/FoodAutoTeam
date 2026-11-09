'use client';
import {Children,isValidElement,useEffect,useId,useLayoutEffect,useRef,useState,type ReactNode,type ComponentPropsWithRef} from 'react';
import {createPortal} from 'react-dom';
import {useQuery} from '@tanstack/react-query';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import {Info} from 'lucide-react';
import {loadKnowledge} from '../lib/knowledge';
import {knowledgeSectionHref} from '../lib/knowledgeLinks';
import {helpValue,resolveHelp,type HelpDefinition,type HelpReference} from '../lib/contextHelp';
import {readHoverHelp,subscribeHoverHelp} from '../lib/helpPreferences';
import {useDensity} from './Density';
import styles from './ContextHelp.module.css';

type Mode='closed'|'peek'|'pinned';
let activeHelp:{id:string;mode:Mode;close:()=>void}|undefined;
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
/** Portal content is mounted on first interaction, so the shared query stays lazy. */
export function ContextHelp({help,definition}:{help?:HelpReference;definition?:HelpDefinition}){
 const resolved=help?resolveHelp(help):definition;
 const id=useId(),trigger=useRef<HTMLButtonElement>(null),panel=useRef<HTMLDivElement>(null),mode=useRef<Mode>('closed');
 const [visible,setVisible]=useState<Mode>('closed');
 const openedByHover=useRef(false);
 const hover=useRef({anchor:false,panel:false}),timers=useRef<{open?:ReturnType<typeof setTimeout>;close?:ReturnType<typeof setTimeout>;hold?:ReturnType<typeof setTimeout>}>({});
 const suppressedUntil=useRef(0),touch=useRef<{x:number;y:number;id:number}|null>(null);
 function clearTimer(key:'open'|'close'|'hold'){clearTimeout(timers.current[key]);timers.current[key]=undefined}
 function show(next:Mode,focused=false){
  clearTimer('open');clearTimer('close');
  if(next!=='closed'){
   if(activeHelp?.id!==id){if(activeHelp?.mode==='pinned'&&next==='peek'&&!focused)return;activeHelp?.close()}
   activeHelp={id,mode:next,close:()=>show('closed')};
  }else if(activeHelp?.id===id)activeHelp=undefined;
  openedByHover.current=next==='peek'&&!focused;
  mode.current=next;setVisible(next);
 }
 function close(){
  if(panel.current?.contains(document.activeElement))trigger.current?.focus({preventScroll:true});
  show('closed');
 }
 function scheduleClose(){
  clearTimer('open');clearTimer('close');
  timers.current.close=setTimeout(()=>{
   if(mode.current!=='pinned'&&!hover.current.anchor&&!hover.current.panel&&!panel.current?.contains(document.activeElement)&&document.activeElement!==trigger.current)show('closed');
  },160);
 }
 useEffect(()=>{
  const button=trigger.current;if(!button)return;
  const anchor=button.closest<HTMLElement>('[data-help-anchor]')??button.closest<HTMLElement>('th,td,dt,h1,h2,h3')??button.parentElement??button;
  anchor.setAttribute('data-help-host','');
  const hiddenMobileLabel=()=>button.parentElement?.classList.contains('fat-mobile-column-help')&&getComputedStyle(button.parentElement).display==='none';
  const enter=(event:PointerEvent)=>{if(event.pointerType==='touch'||hiddenMobileLabel()||!readHoverHelp())return;hover.current.anchor=true;clearTimer('close');if(mode.current==='closed'){clearTimer('open');timers.current.open=setTimeout(()=>{if(readHoverHelp())show('peek')},500)}};
  const unsubscribe=subscribeHoverHelp(()=>{if(!readHoverHelp()){clearTimer('open');hover.current.anchor=false;if(openedByHover.current)show('closed')}});
  const leave=()=>{hover.current.anchor=false;scheduleClose()};
  const cancel=()=>{touch.current=null;clearTimer('hold');window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',up);window.removeEventListener('pointercancel',cancel)};
  const down=(event:PointerEvent)=>{
   // A fresh gesture is independent of the compatibility click following a hold.
   if(!touch.current)suppressedUntil.current=0;
   if(event.pointerType!=='touch'||button.contains(event.target as Node)||hiddenMobileLabel())return;
   if(event.target instanceof Element&&event.target.closest('[data-help-anchor]')!==anchor&&anchor.hasAttribute('data-help-anchor'))return;
   cancel();touch.current={x:event.clientX,y:event.clientY,id:event.pointerId};
   window.addEventListener('pointermove',move,{passive:true});window.addEventListener('pointerup',up);window.addEventListener('pointercancel',cancel);
   timers.current.hold=setTimeout(()=>{suppressedUntil.current=Date.now()+1500;show('pinned')},600);
  };
  const move=(event:PointerEvent)=>{const start=touch.current;if(start&&event.pointerId===start.id&&Math.hypot(event.clientX-start.x,event.clientY-start.y)>10)cancel()};
  const up=()=>{if(suppressedUntil.current>Date.now())suppressedUntil.current=Date.now()+800;cancel()};
  const click=(event:MouseEvent)=>{if(suppressedUntil.current>Date.now()){event.preventDefault();event.stopImmediatePropagation();suppressedUntil.current=0}};
  const context=(event:Event)=>{if(touch.current||suppressedUntil.current>Date.now())event.preventDefault()};
  anchor.addEventListener('pointerenter',enter);anchor.addEventListener('pointerleave',leave);anchor.addEventListener('pointerdown',down);anchor.addEventListener('click',click,true);anchor.addEventListener('contextmenu',context);
  return()=>{unsubscribe();anchor.removeEventListener('pointerenter',enter);anchor.removeEventListener('pointerleave',leave);anchor.removeEventListener('pointerdown',down);anchor.removeEventListener('click',click,true);anchor.removeEventListener('contextmenu',context);cancel();if(activeHelp?.id===id)activeHelp=undefined;clearTimer('open');clearTimer('close')};
 // The listeners read interaction state from refs; keep them stable across renders.
 // eslint-disable-next-line react-hooks/exhaustive-deps
 },[id]);
 useEffect(()=>{
  if(visible==='closed')return;
  const outside=(event:PointerEvent)=>{if(!trigger.current?.contains(event.target as Node)&&!panel.current?.contains(event.target as Node))close()};
  const key=(event:KeyboardEvent)=>{
   if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close()}
   if(event.key==='F1'&&event.shiftKey){event.preventDefault();panel.current?.querySelector<HTMLAnchorElement>('a[data-help-detail]')?.click()}
  };
  document.addEventListener('pointerdown',outside,true);document.addEventListener('keydown',key,true);
  return()=>{document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',key,true)};
 // eslint-disable-next-line react-hooks/exhaustive-deps
 },[visible]);
 if(!resolved)return null;
 return <><button ref={trigger} type="button" className={styles.trigger} data-context-help={help?.id??'page'} aria-label={'Пояснение: '+resolved.title} aria-haspopup="dialog" aria-expanded={visible!=='closed'} aria-controls={visible!=='closed'?id:undefined} aria-keyshortcuts="Shift+F1" onFocus={()=>{if(mode.current==='closed')show('peek',true)}} onBlur={scheduleClose} onClick={event=>{event.stopPropagation();show(mode.current==='pinned'?'closed':'pinned')}}><Info size={16} aria-hidden="true"/></button>{visible!=='closed'&&createPortal(<HelpWindow id={id} definition={resolved} context={help?.context} trigger={trigger} panel={panel} close={close} preserveAnchorFocus={target=>suppressedUntil.current>Date.now()&&target instanceof Node&&!!trigger.current?.closest('[data-help-host]')?.contains(target)} onEnter={()=>{hover.current.panel=true;clearTimer('close')}} onLeave={()=>{hover.current.panel=false;scheduleClose()}} onBlur={scheduleClose}/>,document.body)}</>;
}
function HelpWindow({id,definition,context,trigger,panel,close,preserveAnchorFocus,onEnter,onLeave,onBlur}:{id:string;definition:HelpDefinition;context?:HelpReference['context'];trigger:React.RefObject<HTMLButtonElement|null>;panel:React.RefObject<HTMLDivElement|null>;close:()=>void;preserveAnchorFocus:(target:EventTarget|null)=>boolean;onEnter:()=>void;onLeave:()=>void;onBlur:()=>void}){
 const density=useDensity();
 const query=useQuery({queryKey:['knowledge'],queryFn:loadKnowledge,staleTime:60000});
 const href=knowledgeSectionHref(definition.knowledge,query.data?.items??[]);
 useLayoutEffect(()=>{
  function place(){
   const node=panel.current,button=trigger.current;if(!node||!button)return;
   const viewport=window.visualViewport,top=viewport?.offsetTop??0,left=viewport?.offsetLeft??0,width=viewport?.width??window.innerWidth,height=viewport?.height??window.innerHeight;
   node.style.maxWidth=Math.max(0,width-16)+'px';node.style.maxHeight=Math.max(0,height-16)+'px';
   const box=button.getBoundingClientRect(),size=node.getBoundingClientRect();
   node.style.left=Math.max(left+8,Math.min(box.left,left+width-size.width-8))+'px';
   node.style.top=Math.max(top+8,Math.min(box.bottom+8+size.height<=top+height-8?box.bottom+8:box.top-size.height-8,top+height-size.height-8))+'px';
  }
  place();const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(place);if(panel.current)observer?.observe(panel.current);
  window.addEventListener('resize',place);window.addEventListener('scroll',place,true);window.visualViewport?.addEventListener('resize',place);window.visualViewport?.addEventListener('scroll',place);
  return()=>{observer?.disconnect();window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true);window.visualViewport?.removeEventListener('resize',place);window.visualViewport?.removeEventListener('scroll',place)};
 },[panel,trigger]);
 return <DialogPrimitive.Root open modal={false} onOpenChange={value=>{if(!value)close()}}><DialogPrimitive.Content asChild onOpenAutoFocus={event=>event.preventDefault()} onCloseAutoFocus={event=>event.preventDefault()} onFocusOutside={event=>{if(preserveAnchorFocus(event.detail.originalEvent.target))event.preventDefault()}} aria-describedby={id+'-description'}><div ref={panel} id={id} className={'fat '+styles.dialog} data-density={density} aria-modal="false" onPointerEnter={onEnter} onPointerLeave={onLeave} onBlur={onBlur}>
  <button type="button" className={styles.close} aria-label="Закрыть пояснение" onClick={close}>×</button>
  <DialogPrimitive.Title>{definition.title}</DialogPrimitive.Title><p id={id+'-description'}>{definition.description}</p>
  {(context?.calculation||definition.formula)&&<p className={styles.calculation}>{context?.calculation??definition.formula}</p>}
  {context&&'value' in context&&<p>Результат: {helpValue(context)}.</p>}
  {context?.since&&<p className={styles.meta}>Период данных: {context.since}{context.until?' — '+context.until:''}.</p>}
  {(context?.provider||context?.source)&&<p className={styles.meta}>{[context.provider,context.source].filter(Boolean).join(' · ')}</p>}
  <p className={styles.caveat}>{definition.caveat}</p>
  {context?.complete===false&&<p className={styles.caveat}>Данные загружены не полностью; результат предварительный.</p>}
  {context?.warnings?.filter(Boolean).map((warning,index)=><p className={styles.caveat} key={index}>{warning}</p>)}
  {context?.rounding&&<p className={styles.meta}>Карточка может округлять сумму; расшифровка сохраняет точность полученных данных.</p>}
  <div className={styles.footer}>{href?<a data-help-detail href={href} target="_blank" rel="noopener noreferrer">Подробнее<span className="fat-sr"> — в новой вкладке</span></a>:<span role="status" className={styles.meta}>{query.isPending?'Проверяем статью…':query.isError?'Статья временно недоступна':'Раздел статьи недоступен'}</span>}<kbd>Shift+F1</kbd></div>
 </div></DialogPrimitive.Content></DialogPrimitive.Root>;
}
