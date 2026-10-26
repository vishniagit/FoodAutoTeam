'use client';
import {createContext,useContext,useMemo,type ReactNode} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../lib/api';
import {moduleVisible,type ModuleSettings} from '../lib/moduleVisibility';
import {ErrorState,Skeleton} from './index';

export const moduleSettingsKey=['module-visibility'] as const;
export const moduleSettingsQuery={queryKey:moduleSettingsKey,
 queryFn:({signal}:{signal:AbortSignal})=>api<ModuleSettings>('/v2/settings/modules','GET',undefined,{signal}),
 refetchInterval:30_000,refetchOnWindowFocus:'always' as const,refetchOnReconnect:'always' as const};
const defaults={hiddenModules:[] as string[],visible:(href:string)=>moduleVisible(href)};
const VisibilityContext=createContext(defaults);
export const useModuleVisibility=()=>useContext(VisibilityContext);

export function ModuleVisibilityProvider({children}:{children:ReactNode}){
 const query=useQuery(moduleSettingsQuery);
 const value=useMemo(()=>({hiddenModules:query.data?.hidden_modules??[],visible:(href:string)=>moduleVisible(href,query.data?.hidden_modules)}),[query.data]);
 if(!query.data)return <div className="fat fat-content">{query.isPending?<Skeleton/>:<ErrorState error={query.error} retry={()=>void query.refetch()}/>}</div>;
 return <VisibilityContext.Provider value={value}>{query.error&&<div className="fat fat-content" role="status"><p>Не удалось обновить видимость модулей. Используются последние загруженные настройки.</p><ErrorState error={query.error} retry={()=>void query.refetch()}/></div>}{children}</VisibilityContext.Provider>;
}
