'use client';
import {useState} from 'react';
import {usePathname} from 'next/navigation';
import {PackagingAIWorkspace} from '../../components/PackagingAIWorkspace';
import {useSession} from '../workspace/AppShell';
import {EntityHeader,Tabs} from '../../ui';
import {routes,allowed} from '../../lib/nav';
export function ProductCardStudio(){const user=useSession(),path=usePathname(),[notice,setNotice]=useState('');
 return <><EntityHeader title="ИИ-карточки товара" description="От фото продукта до готового изображения: создание, изменения и история вариантов"/><Tabs active={path} items={routes.filter(item=>(item.href==='/products'||item.href.startsWith('/products/'))&&allowed(item,user.permissions))}/>{notice&&<p className="fat-notice" role="status">{notice}</p>}<PackagingAIWorkspace user={user} notify={setNotice} cardStudio/></>;
}
