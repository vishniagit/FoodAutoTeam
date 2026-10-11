import {Suspense} from 'react';
import {AppShell} from '../../features/workspace/AppShell';
import {Skeleton} from '../../ui';
export default function Layout({children}:{children:React.ReactNode}){return <Suspense fallback={<Skeleton/>}><AppShell>{children}</AppShell></Suspense>;}
