'use client';
import {Children,useEffect,useRef,useState,type ReactNode,type ButtonHTMLAttributes} from 'react';
import Link from 'next/link';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import {Inbox,TriangleAlert} from 'lucide-react';
import {useDensity} from './Density';
import {HelpScope} from './ContextHelp';
import {usePageTitle} from './WorkspaceNavigationContext';
import {PageHeader,type PageHeaderProps} from './PageHeader';
import dialogStyles from './DialogFrame.module.css';
export {PageHeader} from './PageHeader';
export type {PageHeaderProps} from './PageHeader';
export {KpiRow,KpiTile,Sparkline} from './KpiRow';
export type {KpiItem} from './KpiRow';
export {Tabs} from './Tabs';
export {Stars} from './Stars';
export {Select,DateInput,ActionMenu} from './FormControls';
export type {ActionMenuItem} from './FormControls';
export {CollapsiblePanel,DisplayOptions,ExpandableList,InlineDisclosure,useDisplayPreferences} from './DisplayControls';
export function Button({variant='primary',size='default',className='',...props}:ButtonHTMLAttributes<HTMLButtonElement>&{variant?:'primary'|'secondary'|'ghost'|'danger';size?:'default'|'small'}){return <button {...props} className={`fat-button fat-button-${variant}${size==='small'?' fat-button-small':''} ${className}`}/>;}
export function Badge({children,tone='neutral'}:{children:ReactNode;tone?:string}){return <span className={`fat-badge fat-${tone}`}>{children}</span>;}
export function EmptyState({title,description,href,label,action}:{title:string;description:string;href?:string;label?:string;action?:ReactNode}){const controls=action??(href&&<Link className="fat-button fat-button-primary" href={href}>{label??'Открыть'}</Link>);return <section className="fat-empty" data-ui="empty-state"><div className="fat-empty-icon"><Inbox size={20} aria-hidden="true"/></div><div className="fat-empty-body"><h2>{title}</h2><p>{description}</p>{controls&&<div className="fat-empty-actions">{controls}</div>}</div></section>;}
/** Loading placeholder. `lines` draws text-height bars for a short block instead of three cards. */
export function Skeleton({label='Загрузка данных',lines,retry}:{label?:string;lines?:number;retry?:()=>void}={}){
 const [slow,setSlow]=useState(false);
 useEffect(()=>{const timer=setTimeout(()=>setSlow(true),8000);return()=>clearTimeout(timer)},[]);
 return <div className="fat-skeleton" role="status" aria-busy="true" aria-label={label} data-lines={lines||undefined}>{Array.from({length:lines||3},(_,i)=><span key={i} aria-hidden="true"/>)}<p>{label}{slow&&' — данные ещё загружаются…'}</p>{slow&&retry&&<Button type="button" variant="secondary" onClick={retry}>Повторить загрузку</Button>}</div>;
}
/** Compatibility wrapper: registered pages use their canonical navigation name. */
export function EntityHeader({title,description,action,period,primary,menu}:{title:string;description?:string;action?:ReactNode}&Pick<PageHeaderProps,'period'|'primary'|'menu'>){const canonical=usePageTitle()??title;return <PageHeader title={canonical} subtitle={description} period={period} primary={primary??action} menu={menu}/>;}
export function Section({title,children,empty=false,hideWhenEmpty=false,className=''}:{title?:string;children?:ReactNode;empty?:boolean;hideWhenEmpty?:boolean;className?:string}){if(hideWhenEmpty&&(empty||Children.toArray(children).length===0))return null;return <section className={'fat-panel '+className} data-ui="panel">{title&&<h2>{title}</h2>}{children}</section>;}
export function Dialog({open,onOpenChange,title,description,children,footer,side=false,className=''}:{side?:boolean;className?:string;open:boolean;onOpenChange:(value:boolean)=>void;title:string;description?:string;children:ReactNode;footer?:ReactNode}){
 const opener=useRef<HTMLElement|null>(null),content=useRef<HTMLDivElement>(null),density=useDensity();
 useEffect(()=>{
  if(!open)return;
  const viewport=window.visualViewport;
  const update=()=>{content.current?.style.setProperty('--dialog-viewport-height',(viewport?.height??window.innerHeight)+'px');content.current?.style.setProperty('--dialog-viewport-top',(viewport?.offsetTop??0)+'px')};
  update();const frame=requestAnimationFrame(update);viewport?.addEventListener('resize',update);viewport?.addEventListener('scroll',update);
  return()=>{cancelAnimationFrame(frame);viewport?.removeEventListener('resize',update);viewport?.removeEventListener('scroll',update)};
 },[open]);
 return <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}><DialogPrimitive.Portal><DialogPrimitive.Overlay className="fat-overlay"/><DialogPrimitive.Content ref={content} onEscapeKeyDown={event=>{if(content.current?.querySelector('[data-help-scope][data-help-open="true"]'))event.preventDefault()}} onOpenAutoFocus={()=>{opener.current=document.activeElement as HTMLElement|null}} onCloseAutoFocus={event=>{const target=opener.current;if(target?.isConnected&&!target.closest('[inert]')){event.preventDefault();target.focus({preventScroll:true})}}} data-density={density} className={"fat-dialog fat "+dialogStyles.frame+(side?" fat-side-panel":"")+(className?' '+className:'')} {...(!description?{'aria-describedby':undefined}:{})}><HelpScope modal><div className={dialogStyles.header} data-ui="dialog-header"><DialogPrimitive.Title data-ui="dialog-title">{title}</DialogPrimitive.Title><DialogPrimitive.Close className="fat-close fat-icon-button" aria-label="Закрыть">×</DialogPrimitive.Close></div>{description&&<DialogPrimitive.Description className="fat-sr">{description}</DialogPrimitive.Description>}<div className={dialogStyles.body} data-ui="dialog-body">{children}</div>{footer&&<div className={dialogStyles.footer} data-ui="dialog-footer">{footer}</div>}</HelpScope></DialogPrimitive.Content></DialogPrimitive.Portal></DialogPrimitive.Root>;
}
export function Sheet(props:Parameters<typeof Dialog>[0]){return <Dialog {...props}/>;}
/** A short inline error under a form or list: the message, marked as an alert. */
export function ErrorNote({children}:{children:ReactNode}){return <p className="fat-error-note" role="alert"><TriangleAlert size={16} aria-hidden="true"/><span>{children}</span></p>;}
export function ErrorState({error,retry}:{error:Error|null;retry?:()=>void}){const status=(error as {status?:number}|null)?.status,final=status===404;/* a missing record will not appear on retry; access may be granted meanwhile */return <section className="fat-error-state" role="alert"><div className="fat-error-icon"><TriangleAlert size={22} aria-hidden="true"/></div><div><h2>{status===403?'Недостаточно прав доступа':status===401?'Требуется вход':status===404?'Не найдено':'Не удалось выполнить действие'}</h2><p>{error?.message??'Не удалось загрузить данные'}</p>{retry&&!final&&<Button type="button" variant="secondary" onClick={retry}>Повторить</Button>}</div></section>;}
