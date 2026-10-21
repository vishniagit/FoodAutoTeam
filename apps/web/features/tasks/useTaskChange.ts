'use client';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
export function useChange(onDone?:()=>void){const client=useQueryClient();return useMutation({onMutate:()=>client.cancelQueries({queryKey:['tasks-v2']}),mutationFn:({task,status}:{task:{id:string;version:number};status:string})=>api('/tasks/'+task.id,'PATCH',{version:task.version,status}),
 onSettled:async()=>{await Promise.all([client.invalidateQueries({queryKey:['tasks-v2']}),client.invalidateQueries({queryKey:['task']}),client.invalidateQueries({queryKey:['day']})]);onDone?.();}});}
