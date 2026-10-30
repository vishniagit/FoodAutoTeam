'use client';
import dynamic from 'next/dynamic';
import {useQueryClient} from '@tanstack/react-query';
import {PageHeader,ErrorState,Skeleton} from '../../ui';
import {useSession} from './AppShell';
import styles from './RetainedTool.module.css';
import {useNotice} from '../../ui/Toast';
const Designer=dynamic(()=>import('../../components/DesignerWorkspace').then(module=>module.DesignerWorkspace),{loading:()=> <Skeleton/>});
export function DesignerTool(){
 const user=useSession(),client=useQueryClient(),[notice,inline]=useNotice();
 return <div className={styles.frame}><PageHeader title="Студия дизайнера" subtitle="Библиотека проектов, исходников и согласования"/>{!user.permissions.includes('design.read')?<ErrorState error={Object.assign(new Error('Нет права открывать студию дизайнера'),{status:403})}/>:<div className={styles.body}>{inline}<Designer user={user} notify={notice} onChange={async()=>{await client.invalidateQueries({queryKey:['products']});await client.invalidateQueries({queryKey:['day']})}}/></div>}</div>;
}
