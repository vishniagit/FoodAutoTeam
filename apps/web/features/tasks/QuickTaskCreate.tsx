'use client';
import {useEffect,useState} from 'react';
import {Plus} from 'lucide-react';
import {useToast} from '../../ui/Toast';
import {useQueryClient} from '@tanstack/react-query';
import {CreateTaskDialog} from '../../components/TaskDialogs';
import {useSession} from '../workspace/AppShell';
import styles from './QuickTaskCreate.module.css';
export function QuickTaskCreate({open,onOpenChange}:{open:boolean;onOpenChange:(value:boolean)=>void}){
 const user=useSession(),client=useQueryClient(),toast=useToast();const [online,setOnline]=useState(true);
 useEffect(()=>{const update=()=>setOnline(navigator.onLine);update();window.addEventListener('online',update);window.addEventListener('offline',update);return()=>{window.removeEventListener('online',update);window.removeEventListener('offline',update)}},[]);
 if(!user.permissions.includes('tasks.write'))return null;
 return <><button type="button" className={styles.plus} data-ui="quick-add" aria-label="Создать задачу" title="Добавить задачу из любого раздела" onClick={()=>onOpenChange(true)}><Plus size={24} aria-hidden="true"/><span>Создать задачу</span></button>
 {open&&<CreateTaskDialog user={user} online={online} initialRole={user.roles[0]} onClose={()=>onOpenChange(false)} onSaved={()=>{onOpenChange(false);toast({text:'Задача создана',action:{href:'/tasks?view=open',label:'Открыть задачи'}});for(const key of ['tasks-v2','day','team'])void client.invalidateQueries({queryKey:[key]})}}/>}</>;
}
