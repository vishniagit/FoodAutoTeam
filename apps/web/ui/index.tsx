'use client';
import type {ReactNode,ButtonHTMLAttributes} from 'react';
import Link from 'next/link';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import type {LucideIcon} from 'lucide-react';
import {SearchX,TriangleAlert} from 'lucide-react';
export {Tabs} from './Tabs';
export {Stars} from './Stars';
export {CollapsiblePanel,DisplayOptions,ExpandableList,InlineDisclosure,useDisplayPreferences} from './DisplayControls';
export function Button({variant='primary',size='default',className='',...props}:ButtonHTMLAttributes<HTMLButtonElement>&{variant?:'primary'|'secondary'|'ghost'|'danger';size?:'default'|'small'}){return <button {...props} className={`fat-button fat-button-${variant}${size==='small'?' fat-button-small':''} ${className}`}/>;}
export function Badge({children,tone='neutral'}:{children:ReactNode;tone?:string}){return <span className={`fat-badge fat-${tone}`}>{children}</span>;}
export function KpiTile({label,value,href,note,icon:Icon,tone}:{label:string;value:ReactNode;href?:string;note?:string;icon?:LucideIcon;tone?:'violet'|'blue'|'mint'|'amber'|'rose'|'slate'}){const body=<><span className="fat-kpi-head"><span>{label}</span>{Icon&&<span className="fat-kpi-icon" aria-hidden="true"><Icon size={18} strokeWidth={1.8}/></span>}</span><strong>{value}</strong>{note&&<small>{note}</small>}</>;return href?<Link className="fat-kpi" data-tone={tone} href={href}>{body}</Link>:<article className="fat-kpi" data-tone={tone}>{body}</article>;}
export function EmptyState({title,description,href,label,action}:{title:string;description:string;href?:string;label?:string;action?:ReactNode}){return <section className="fat-empty"><div className="fat-empty-icon"><SearchX size={24} aria-hidden="true"/></div><h2>{title}</h2><p>{description}</p>{action??(href&&<Link className="fat-button fat-button-primary" href={href}>{label??'Открыть'}</Link>)}</section>;}
export function Skeleton(){return <div className="fat-skeleton" role="status" aria-busy="true" aria-label="Загрузка данных"><span/><span/><span/></div>;}
export function EntityHeader({title,description,action}:{title:string;description?:string;action?:ReactNode}){return <div className="fat-heading"><div><h1>{title}</h1>{description&&<p>{description}</p>}</div>{action}</div>;}
export function Dialog({open,onOpenChange,title,description,children}:{open:boolean;onOpenChange:(value:boolean)=>void;title:string;description?:string;children:ReactNode}){return <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}><DialogPrimitive.Portal><DialogPrimitive.Overlay className="fat-overlay"/><DialogPrimitive.Content className="fat-dialog fat" {...(!description?{'aria-describedby':undefined}:{})}><DialogPrimitive.Title>{title}</DialogPrimitive.Title>{description&&<DialogPrimitive.Description className="fat-sr">{description}</DialogPrimitive.Description>}<DialogPrimitive.Close className="fat-close fat-icon-button" aria-label="Закрыть">×</DialogPrimitive.Close>{children}</DialogPrimitive.Content></DialogPrimitive.Portal></DialogPrimitive.Root>;}
export function Sheet(props:Parameters<typeof Dialog>[0]){return <Dialog {...props}/>;}
export function ErrorState({error,retry}:{error:Error|null;retry?:()=>void}){return <section className="fat-error-state" role="alert"><div className="fat-error-icon"><TriangleAlert size={22} aria-hidden="true"/></div><div><h2>Не удалось выполнить действие</h2><p>{error?.message??'Не удалось загрузить данные'}</p>{retry&&<Button variant="secondary" onClick={retry}>Повторить</Button>}</div></section>;}
