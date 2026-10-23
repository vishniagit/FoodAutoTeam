'use client';
import type {ReactNode} from 'react';
import {usePageActions,usePageTabs,usePageMenu,usePageHelp} from './WorkspaceNavigationContext';
import styles from './PageHeader.module.css';
import type {HelpReference} from '../lib/contextHelp';
import {ContextHelp} from './ContextHelp';
export type PageHeaderProps={title:string;subtitle?:string;period?:ReactNode;primary?:ReactNode;menu?:ReactNode;help?:HelpReference};
/** A consistent heading, period, primary action and page menu for every workspace. */
export function PageHeader({title,subtitle,period,primary,menu,help}:PageHeaderProps){
 const definition=usePageHelp();
 const options=usePageActions(),tabs=usePageTabs(),renderMenu=usePageMenu(),tools=renderMenu?renderMenu(menu):menu===undefined?options:menu;
 return <><header className={'fat-heading '+styles.header} data-ui="page-header"><div className={styles.title}><h1 aria-label={title}>{title}{(help||definition)&&<ContextHelp help={help} definition={definition}/>}</h1>{subtitle&&<p>{subtitle}</p>}</div>{(period||primary)&&<div className={styles.actions} data-ui="page-actions">{period}{primary}</div>}{tools&&<div className={styles.menu}>{tools}</div>}</header>{tabs}</>;
}
