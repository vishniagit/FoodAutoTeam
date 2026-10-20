'use client';
import type {ReactNode} from 'react';
import {usePageActions,usePageTabs,usePageMenu} from './WorkspaceNavigationContext';
import styles from './PageHeader.module.css';
export type PageHeaderProps={title:string;subtitle?:string;period?:ReactNode;primary?:ReactNode;menu?:ReactNode};
/** A consistent heading, period, primary action and page menu for every workspace. */
export function PageHeader({title,subtitle,period,primary,menu}:PageHeaderProps){
 const options=usePageActions(),tabs=usePageTabs(),renderMenu=usePageMenu(),tools=renderMenu?renderMenu(menu):menu===undefined?options:menu;
 return <><header className={'fat-heading '+styles.header} data-ui="page-header"><div className={styles.title}><h1>{title}</h1>{subtitle&&<p>{subtitle}</p>}</div>{(period||primary)&&<div className={styles.actions} data-ui="page-actions">{period}{primary}</div>}{tools&&<div className={styles.menu}>{tools}</div>}</header>{tabs}</>;
}
