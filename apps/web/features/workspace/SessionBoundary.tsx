'use client';
import {createContext,useContext,useEffect,useRef,useState,type ReactNode} from 'react';
import {QueryClientProvider} from '@tanstack/react-query';
import type {User} from '../../lib/types';
import {createQueryClient} from '../../lib/query';
import {sessionScope} from '../../lib/sessionScope';

const SessionContext=createContext<User|null>(null);
export function useSession(){const user=useContext(SessionContext);if(!user)throw new Error('Session provider is missing');return user;}

/** The keyed subtree owns queries, mutations, dialogs and local selections for exactly one access policy. */
export function SessionBoundary({user,children}:{user:User;children:ReactNode}){
 return <SessionClient key={sessionScope(user)} user={user}>{children}</SessionClient>;
}
function SessionClient({user,children}:{user:User;children:ReactNode}){
 const [client]=useState(()=>createQueryClient(sessionScope(user))),lifetime=useRef({generation:0});
 useEffect(()=>{
  const state=lifetime.current,generation=++state.generation;
  return()=>{queueMicrotask(()=>{
   // StrictMode replays setup immediately; it still owns this cache.
   if(state.generation!==generation)return;
   for(const mutation of client.getMutationCache().getAll()){
    // A completed operation from the previous account must not navigate the new workspace.
    mutation.setOptions({...mutation.options,onSuccess:undefined,onError:undefined,onSettled:undefined});
   }
   void client.cancelQueries().then(()=>client.clear());
  })};
 },[client]);
 return <SessionContext.Provider value={user}><QueryClientProvider client={client}>{children}</QueryClientProvider></SessionContext.Provider>;
}
