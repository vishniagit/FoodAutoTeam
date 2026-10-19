'use client';
import {createContext,useContext,type ReactNode} from 'react';
const WorkspaceNavigationContext=createContext(false);
const PageTitleContext=createContext<string|undefined>(undefined);
/** The shell renders cross-page navigation once, including loading/error states. */
export function WorkspaceNavigationProvider({children,pageTitle}:{children?:ReactNode;pageTitle?:string}){return <WorkspaceNavigationContext.Provider value={true}><PageTitleContext.Provider value={pageTitle}>{children}</PageTitleContext.Provider></WorkspaceNavigationContext.Provider>;}
export function useWorkspaceNavigation(){return useContext(WorkspaceNavigationContext);}

/** The shell supplies canonical names only for registered pages, never entity titles. */
export function usePageTitle(){return useContext(PageTitleContext);}
