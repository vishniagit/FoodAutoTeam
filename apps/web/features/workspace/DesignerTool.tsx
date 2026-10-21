'use client';
import {useState} from 'react';
import dynamic from 'next/dynamic';
import {useQueryClient} from '@tanstack/react-query';
import {PageHeader,ErrorState,Skeleton} from '../../ui';
import {useSession} from './AppShell';
import styles from './RetainedTool.module.css';
const Designer=dynamic(()=>import('../../components/DesignerWorkspace').then(module=>module.DesignerWorkspace),{loading:()=> <Skeleton/>});
export function DesignerTool(){
 const user=useSession(),client=useQueryClient(),[notice,setNotice]=useState('');
 return <div className={styles.frame}><PageHeader title="Студия дизайнера" subtitle="Библиотека проектов, исходников и согласования"/>{!user.permissions.includes('design.read')?<ErrorState error={Object.assign(new Error('Нет права открывать студию дизайнера'),{status:403})}/>:<div className={styles.body}>{notice&&<p role="status">{notice}</p>}<Designer user={user} notify={setNotice} onChange={async()=>{await client.invalidateQueries({queryKey:['products']});await client.invalidateQueries({queryKey:['day']})}}/></div>}</div>;
}
