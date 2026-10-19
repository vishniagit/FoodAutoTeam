'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {Plus,X} from 'lucide-react';
import {useQueryClient} from '@tanstack/react-query';
import {CreateTaskDialog} from '../../components/TaskDialogs';
import {useSession} from '../workspace/AppShell';
import styles from './QuickTaskCreate.module.css';
export function QuickTaskCreate({open,onOpenChange}:{open:boolean;onOpenChange:(value:boolean)=>void}){
 const user=useSession(),client=useQueryClient();const [online,setOnline]=useState(true),[created,setCreated]=useState(false);
 useEffect(()=>{const update=()=>setOnline(navigator.onLine);update();window.addEventListener('online',update);window.addEventListener('offline',update);return()=>{window.removeEventListener('online',update);window.removeEventListener('offline',update)}},[]);
 if(!user.permissions.includes('tasks.write'))return null;
 return <><button type="button" className={styles.plus} data-ui="quick-add" aria-label="Magic Plus — новая задача" title="Добавить задачу из любого раздела" onClick={()=>{setCreated(false);onOpenChange(true)}}><Plus size={24} aria-hidden="true"/><span>Новая задача</span></button>
 {open&&<CreateTaskDialog user={user} online={online} initialRole={user.roles[0]} onClose={()=>onOpenChange(false)} onSaved={()=>{onOpenChange(false);setCreated(true);for(const key of ['tasks-v2','day','team'])void client.invalidateQueries({queryKey:[key]})}}/>}
 {created&&<div className={styles.toast} role="status"><span>Задача создана</span><Link href="/tasks?view=open" onClick={()=>setCreated(false)}>Открыть задачи</Link><button type="button" aria-label="Скрыть сообщение" onClick={()=>setCreated(false)}><X size={16}/></button></div>}</>;
}
