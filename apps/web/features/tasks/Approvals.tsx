'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useQueryClient} from '@tanstack/react-query';
import {TeamTaskMessenger} from '../../components/TeamTaskMessenger';
import {useSession} from '../workspace/AppShell';
import {EntityHeader} from '../../ui';
export function Approvals(){const user=useSession(),client=useQueryClient(),params=useSearchParams();const [revision,setRevision]=useState(0),[toast,setToast]=useState('');return <><EntityHeader title="Задачи и согласования"/>{toast&&<p role="status">{toast}</p>}<TeamTaskMessenger user={user} revision={revision} initialFilter="approvals" initialTarget={params.get('id')?{kind:'approval',id:params.get('id')!}:null} renderTask={task=><Link className="fat-button fat-button-secondary" href={'/tasks/'+task.id}>Открыть задачу →</Link>} notify={setToast} onChange={async()=>{setRevision(r=>r+1);await client.invalidateQueries({queryKey:['day']});}}/></>;}
