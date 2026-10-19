'use client';
import {useRef} from 'react';
/** Reuse the request identity for an unchanged payload, including a network retry. */
export function useSupplyRequest(){const last=useRef<{body:string;key:string}|null>(null);return <T extends object>(body:T)=>{const serialized=JSON.stringify(body);if(last.current?.body!==serialized)last.current={body:serialized,key:crypto.randomUUID()};return {...body,idempotency_key:last.current.key};};}
