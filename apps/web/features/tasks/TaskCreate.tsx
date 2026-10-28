'use client';
import {useEffect,useState} from 'react';
import {useQuery,useMutation} from '@tanstack/react-query';
import {useForm,useWatch} from 'react-hook-form';
import {z} from 'zod';
import {zodResolver} from '@hookform/resolvers/zod';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {Button,ErrorState,Select,ErrorNote} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import {taskTitle} from './taskModel';
const schema=z.object({title:z.string().trim().min(3,'Введите не менее 3 символов').max(200),role:z.string(),priority:z.enum(['normal','high']),due_days:z.number().int('Введите целое число дней').min(1).max(365)});
type Template={code:string;title:string;role:string;calendar_sla_minutes:number;checklist:{key:string;label:string}[]};
// A free task, or one from a template that brings its steps and role.
export function CreateTask({onCreated}:{onCreated:()=>void}){const user=useSession();const form=useForm<z.infer<typeof schema>>({resolver:zodResolver(schema),defaultValues:{title:'',role:user.roles[0],priority:'normal',due_days:2}});
 const values=useWatch({control:form.control});
 const templates=useQuery({queryKey:['task-templates'],queryFn:()=>api<{rows:Template[]}>('/task-types')});const [code,setCode]=useState(''),[created,setCreated]=useState(false);
 useEffect(()=>{if(created)onCreated()},[created,onCreated]);
 const roles=Object.entries(roleNames).filter(([role])=>user.roles.some(r=>r==='admin'||r==='head')||user.roles.includes(role));
 const usable=(templates.data?.rows??[]).filter(t=>roles.some(([role])=>role===t.role)).sort((a,b)=>a.title.localeCompare(b.title,'ru'));
 const template=usable.find(t=>t.code===code);
 const pick=(next:string)=>{setCode(next);const t=usable.find(x=>x.code===next);if(t){form.setValue('title',t.title);form.setValue('role',t.role);form.setValue('due_days',Math.max(1,Math.round(t.calendar_sla_minutes/1440)));}};
 const mutation=useMutation({mutationFn:(body:z.infer<typeof schema>)=>template?api('/task-types/'+template.code+'/create','POST',{title:taskTitle(body.title),due_minutes:body.due_days*1440}):api('/tasks','POST',{...body,title:taskTitle(body.title)}),onSuccess:()=>setCreated(true)});
 return <GuardedForm draft={{values,code}} busy={mutation.isPending} clean={created} error={mutation.error} unsafeCreate reviewHref="/tasks?view=open" onSubmit={form.handleSubmit(body=>mutation.mutateAsync(body))}>
  {usable.length>0&&<Select label="Шаблон" value={code} onChange={e=>pick(e.target.value)}><option value="">Без шаблона</option>{usable.map(t=><option key={t.code} value={t.code}>{t.title}</option>)}</Select>}
  {template&&<div className="fat-muted"><strong>Шаги из шаблона</strong><ol style={{margin:'4px 0 0',paddingLeft:20}}>{template.checklist.map(s=><li key={s.key}>{s.label}</li>)}</ol></div>}
  <label>Название<input {...form.register('title')} maxLength={200}/></label>{form.formState.errors.title&&<ErrorNote>{form.formState.errors.title.message}</ErrorNote>}
  <Select label="Исполнитель по роли" {...form.register('role')}>{roles.filter(([key])=>!template||key===template.role).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select>
  <HelpField help={{id:'tasks.duration'}}>Срок, дней<input type="number" {...form.register('due_days',{valueAsNumber:true})} min={1} max={365}/></HelpField>
  {!template&&<Select label="Приоритет" {...form.register('priority')}><option value="normal">Обычный</option><option value="high">Высокий</option></Select>}
  {mutation.error&&<ErrorState error={mutation.error}/>}<Button disabled={mutation.isPending} type="submit">Создать</Button></GuardedForm>;}

import {HelpField} from '../../ui/ContextHelp';
