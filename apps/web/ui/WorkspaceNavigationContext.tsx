'use client';
import {createContext,useContext,type ReactNode} from 'react';
import type {HelpDefinition} from '../lib/contextHelp';
const WorkspaceNavigationContext=createContext(false);
const PageTitleContext=createContext<string|undefined>(undefined);
const PageActionsContext=createContext<ReactNode>(null);
const PageMenuContext=createContext<((extras?:ReactNode)=>ReactNode)|undefined>(undefined);
const PageTabsContext=createContext<ReactNode>(null);
const PageHelpContext=createContext<HelpDefinition|undefined>(undefined);
/** The shell renders cross-page navigation once, including loading/error states. */
export function WorkspaceNavigationProvider({children,pageTitle,pageActions,pageTabs,pageMenu,pageHelp}:{children?:ReactNode;pageTitle?:string;pageActions?:ReactNode;pageTabs?:ReactNode;pageMenu?:(extras?:ReactNode)=>ReactNode;pageHelp?:HelpDefinition}){return <WorkspaceNavigationContext.Provider value={true}><PageTitleContext.Provider value={pageTitle}><PageActionsContext.Provider value={pageActions}><PageTabsContext.Provider value={pageTabs}><PageMenuContext.Provider value={pageMenu}><PageHelpContext.Provider value={pageHelp}>{children}</PageHelpContext.Provider></PageMenuContext.Provider></PageTabsContext.Provider></PageActionsContext.Provider></PageTitleContext.Provider></WorkspaceNavigationContext.Provider>;}
export function useWorkspaceNavigation(){return useContext(WorkspaceNavigationContext);}

/** The shell supplies canonical names only for registered pages, never entity titles. */
export function usePageTitle(){return useContext(PageTitleContext);}
export function usePageActions(){return useContext(PageActionsContext);}
export function usePageTabs(){return useContext(PageTabsContext);}

export function usePageMenu(){return useContext(PageMenuContext);}
export function usePageHelp(){return useContext(PageHelpContext);}
