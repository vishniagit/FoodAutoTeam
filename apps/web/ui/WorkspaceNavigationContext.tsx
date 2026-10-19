'use client';
import {createContext,useContext,type ReactNode} from 'react';
const WorkspaceNavigationContext=createContext(false);
/** The shell renders cross-page navigation once, including loading/error states. */
export function WorkspaceNavigationProvider({children}:{children:ReactNode}){return <WorkspaceNavigationContext.Provider value={true}>{children}</WorkspaceNavigationContext.Provider>;}
export function useWorkspaceNavigation(){return useContext(WorkspaceNavigationContext);}
