'use client';
import {LayoutGrid,Users,BookOpen,Truck,ClipboardList,Building2,FileText,Wallet,ShieldCheck,type LucideIcon} from 'lucide-react';
import {ActionTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {usePathname,useSearchParams} from 'next/navigation';
import {ProductScope} from '../products/ProductScope';
import {selectedProduct} from '../../lib/productContext';
import {useSession} from './AppShell';
import {EntityHeader} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {LegacyModule} from './LegacyModule';
// Same first-tab names as the redesigned section pages.
const rootLabels:Record<string,string>={'/sales':'Сводка','/finance':'Прибыль','/supply':'Что заказать','/settings':'Состояние'};
const descriptions:Record<string,string>={orders:'Заказы, сроки и согласование закупок',suppliers:'Контакты, условия работы и предложения поставщиков',shipments:'Планы отправки и приёмки товаров',rfq:'Запросы коммерческих предложений и сравнение условий',knowledge:'Регламенты и инструкции команды',processes:'Карты процессов, роли и история версий',expenses:'Статьи расходов и распределение затрат',cash:'Оплаты заказов и контроль обязательств',payouts:'Сверка начислений с поступлениями',launch:'Подготовка и запуск новых товаров'};
const icons:Record<string,LucideIcon>={'/team':Users,'/team/people':Users,'/team/knowledge':BookOpen,'/team/processes':ClipboardList,'/supply/orders':ClipboardList,'/supply/shipments':Truck,'/supply/suppliers':Building2,'/supply/rfq':FileText,'/finance':Wallet,'/settings/access':ShieldCheck};
export function Section({title,module,root}:{title:string;module?:string;root:string}){const user=useSession(),path=usePathname(),params=useSearchParams(),sku=selectedProduct(params);const links=routes.filter(i=>(i.href===root||i.href.startsWith(root+'/'))&&allowed(i,user.permissions)).map(i=>i.href===root&&rootLabels[root]?{...i,label:rootLabels[root]}:i);return <div className={styles.workspace}><EntityHeader title={title} description={module?descriptions[module]:undefined}/>{root==='/products'&&sku&&<ProductScope sku={sku}/>}{module?<LegacyModule module={module}/>:<ActionTiles items={links.filter(i=>i.href!==path).map(i=>({href:i.href,label:i.label,note:'Открыть раздел',icon:icons[i.href]??LayoutGrid}))}/>}</div>;}
