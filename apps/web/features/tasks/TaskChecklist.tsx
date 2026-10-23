'use client';
import {useRef,useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState} from '../../ui';
import styles from './Tasks.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
type Step={key:string|null;label:string;done:boolean};
export type Checkable={id:string;version:number;checklist:Step[];checklist_fixed:boolean;can_update:boolean;status:string};
/** Steps of the task: ticked, added and removed by the person doing it. */
export function TaskChecklist({task,writable}:{task:Checkable;writable:boolean}){const client=useQueryClient();const [draft,setDraft]=useState('');const [pending,setPending]=useState<Step[]|null>(null);
 const lock=useRef(false);
 const save=useMutation({onMutate:(payload:{version:number;items:Step[]})=>setPending(payload.items),mutationFn:(payload:{version:number;items:Step[]})=>api('/v2/tasks/'+task.id+'/checklist','PUT',payload),
  onSuccess:()=>setDraft(''),onSettled:async()=>{await Promise.all([client.invalidateQueries({queryKey:['task']}),client.invalidateQueries({queryKey:['tasks-v2']})]);setPending(null);}});
 const run=async(items:Step[])=>{if(lock.current)return;lock.current=true;try{await save.mutateAsync({version:task.version,items})}catch{/* Error stays beside the checklist. */}finally{lock.current=false}};
 const open=['open','in_progress','waiting'].includes(task.status);const edit=writable&&task.can_update&&open;// Shown at once as ticked; the server answer replaces it, or puts it back on error.
 const steps=pending??task.checklist;
 if(!steps.length&&!edit)return null;
 const done=steps.filter(s=>s.done).length;
 return <div className={styles.checklist}><HelpHeading as="h3" help={{id:'tasks-task-checklist.e2d16a37'}}>Шаги{steps.length>0&&<span> · {done} из {steps.length}</span>}</HelpHeading>
  {steps.length>0&&<ul>{steps.map((s,i)=><li key={s.key??i}><label><input type="checkbox" checked={s.done} disabled={!edit||save.isPending} onChange={()=>void run(steps.map((x,j)=>j===i?{...x,done:!x.done}:x))}/><span data-done={s.done}>{s.label}</span></label>
   {edit&&!task.checklist_fixed&&<button type="button" className={`fat-icon-button fat-icon-button-danger ${styles.remove}`} aria-label={'Удалить шаг «'+s.label+'»'} disabled={save.isPending} onClick={()=>void run(steps.filter((_,j)=>j!==i))}>×</button>}</li>)}</ul>}
  {edit&&!task.checklist_fixed&&steps.length<30&&<form className={styles.addStep} onSubmit={e=>{e.preventDefault();const label=draft.trim();if(label&&!lock.current)void run([...steps,{key:null,label,done:false}]);}}>
   <input disabled={save.isPending} aria-label="Новый шаг" placeholder={steps.length?'Ещё шаг':'Разбейте задачу на шаги: например, «Собрать коробки»'} value={draft} maxLength={200} onChange={e=>setDraft(e.target.value)}/>
   <Button type="submit" variant="secondary" disabled={!draft.trim()||save.isPending}>Добавить</Button></form>}
  {task.checklist_fixed&&edit&&<p className="fat-muted">Шаги из типовой задачи: их можно отмечать, но не менять.</p>}
  {save.error&&<ErrorState error={save.error}/>}
 </div>;}
