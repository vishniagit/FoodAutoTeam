"use client";
import {useCallback,useEffect,useRef,useState} from 'react';
import {api} from './api';
import type {Employee,Rule,SKU,User} from './types';
import {ScopedWorkspaceRequests} from './scopedWorkspaceRequests';
import {workspaceRequirements,type WorkspaceResource} from './workspaceRequirements';
type Member={role:string;name:string;open_tasks:number};
type ResourceData={skus:SKU[];employees:Employee[];team:Member[];rules:Rule[];notificationPresence:{items:{id:string}[]}};
type Entry={user:User;scope:string;data:ResourceData[WorkspaceResource]|null;error:string|null};
type Cache=Partial<Record<WorkspaceResource,Entry>>;
const scopeOf=(user:User)=>JSON.stringify([user.roles,user.permissions]);
const paths:Record<WorkspaceResource,string>={skus:'/catalog',employees:'/employees',team:'/team',rules:'/automation',notificationPresence:'/notifications-page?limit=1&unread=true&resolved=false'};
export function useWorkspaceCommonData(user:User|null,page:string,modal:boolean){
 const [cache,setCache]=useState<Cache>({});const cacheRef=useRef<Cache>({}),reads=useRef(new ScopedWorkspaceRequests<User>()),pending=useRef(new Map<WorkspaceResource,{user:User;scope:string;promise:Promise<void>}>()),plan=useRef<WorkspaceResource[]>([]);
 const scope=user?scopeOf(user):'';
 const key=JSON.stringify(user?workspaceRequirements(page,modal,user.permissions):[]);
 const request=useCallback(async(u:User,resource:WorkspaceResource,force=false)=>{
  const requestScope=scopeOf(u);const existing=cacheRef.current[resource];if(!force&&existing?.user===u&&existing.scope===requestScope&&existing.data!==null&&!existing.error)return;
  const inflight=pending.current.get(resource);if(!force&&inflight?.user===u&&inflight.scope===requestScope)return inflight.promise;
  const lease=reads.current.begin(u,resource);if(!lease)return;
  const promise=api<ResourceData[WorkspaceResource]>(paths[resource]).then(data=>{if(!reads.current.current(lease)||scopeOf(u)!==requestScope)return;const entry={user:u,scope:requestScope,data,error:null};cacheRef.current={...cacheRef.current,[resource]:entry};setCache(old=>({...old,[resource]:entry}));}).catch(e=>{if(!reads.current.current(lease)||scopeOf(u)!==requestScope)return;const entry={user:u,scope:requestScope,data:existing?.user===u&&existing.scope===requestScope?existing.data:null,error:e instanceof Error?e.message:'Не удалось загрузить данные'};cacheRef.current={...cacheRef.current,[resource]:entry};setCache(old=>({...old,[resource]:entry}));}).finally(()=>{if(pending.current.get(resource)?.promise===promise)pending.current.delete(resource);});
  pending.current.set(resource,{user:u,scope:requestScope,promise});await promise;
 },[]);
 useEffect(()=>{const session=reads.current;session.activate(user);return()=>{session.activate(null);};},[user,scope]);
 useEffect(()=>{const resources:WorkspaceResource[]=JSON.parse(key);plan.current=resources;if(user)for(const resource of resources)void request(user,resource);},[key,user,scope,request]);
 const load=useCallback(async(u:User)=>{
  const lease=reads.current.begin(u,'active-refresh');if(!lease)return false;const startedScope=scopeOf(u);const resources=plan.current;
  // A mutation can affect another form's choices. Keep the active ready view,
  // invalidate inactive caches and independently refresh only active sources.
  for(const resource of Object.keys(paths) as WorkspaceResource[]){if(!resources.includes(resource)){reads.current.begin(u,resource);pending.current.delete(resource);}}
  const active:Cache={};for(const resource of resources){const entry=cacheRef.current[resource];if(entry?.user===u)active[resource]=entry;}
  cacheRef.current=active;setCache(active);await Promise.all(resources.map(resource=>request(u,resource,true)));if(scopeOf(u)!==startedScope||!reads.current.current(lease))return false;const failed=resources.find(resource=>cacheRef.current[resource]?.error);if(failed)throw new Error(cacheRef.current[failed]?.error||'Не удалось обновить справочник');return true;
 },[request]);
 const reset=useCallback(()=>{reads.current.activate(null);cacheRef.current={};pending.current.clear();setCache({});},[]);
 const retry=useCallback(async(u:User,resource:WorkspaceResource)=>{await request(u,resource,true);},[request]);
 const editRules=useCallback((u:User,id:string,threshold:number)=>{if(!reads.current.begin(u,'rules'))return;const existing=cacheRef.current.rules;if(existing?.user!==u||existing.scope!==scopeOf(u)||!existing.data)return;const entry={...existing,data:(existing.data as Rule[]).map(row=>row.id===id?{...row,threshold}:row)};cacheRef.current={...cacheRef.current,rules:entry};setCache(old=>({...old,rules:entry}));},[]);
 const data=<K extends WorkspaceResource>(resource:K):ResourceData[K]|null=>{const entry=cache[resource];return entry?.user===user&&entry.scope===scope?entry.data as ResourceData[K]|null:null;};
 const ready=(resource:WorkspaceResource)=>data(resource)!==null;
 const error=(resource:WorkspaceResource)=>cache[resource]?.user===user&&cache[resource]?.scope===scope?cache[resource]?.error:null;
 return {skus:data('skus')||[],employees:data('employees')||[],team:data('team')||[],rules:data('rules')||[],notificationCount:data('notificationPresence')?.items.length?1:0,ready,error,load,reset,retry,request,editRules};
}
