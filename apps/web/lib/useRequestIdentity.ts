'use client';
import {useRef} from 'react';
/** One identity per submitted payload for this editor, including retries after a lost response. */
export function useRequestIdentity(){
 const keys=useRef(new Map<string,string>());
 return <T extends object>(body:T,field='idempotency_key')=>{
  const fingerprint=JSON.stringify(body);let key=keys.current.get(fingerprint);
  if(!key){key=crypto.randomUUID();keys.current.set(fingerprint,key)}
  return {...body,[field]:key} as T&Record<string,string>;
 };
}
