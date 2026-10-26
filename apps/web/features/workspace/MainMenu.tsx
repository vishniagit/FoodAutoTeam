'use client';
import type {CSSProperties} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {ArrowUpRight,ListTodo,Package,Palette,TrendingUp,Truck,Wallet,Users,Settings,RefreshCw,Sparkles,type LucideIcon} from 'lucide-react';
import {api} from '../../lib/api';
import {money,number,timestamp} from '../../lib/format';
import {workspaceSections,routeFor} from '../../lib/nav';
import {workspaceNavigation} from '../../lib/workspaceNavigation';
import {workspaceRoot} from '../../lib/navigation/registry';
import {Button} from '../../ui';
import {useSession} from './AppShell';
import type {Day} from './MyDay';
import {useModuleVisibility} from './ModuleVisibility';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import type {HelpReference} from '../../lib/contextHelp';
type Team={people:number;roles:{open:number}[]};
type Tile={href:string;label:string;icon:LucideIcon;tone:string;value:string;caption:string;note:string;badge?:string;feature?:boolean;help?:HelpReference};
export function MainMenu({day,refresh,updating,refreshError}:{day:Day;refresh:()=>Promise<unknown>;updating:boolean;refreshError:boolean}){
 const user=useSession(),{hiddenModules,visible}=useModuleVisibility();
 const team=useQuery({queryKey:['team-roles'],queryFn:()=>api<Team>('/v2/team/roles'),enabled:user.permissions.includes('team.read'),refetchInterval:30000});
 const product=day.kpis.find(k=>k.href==='/products'),stock=day.kpis.find(k=>k.href==='/supply'),sales=day.kpis.find(k=>k.href==='/sales'&&k.format==='money');
 const ready=day.integrations.filter(i=>i.status==='ready').length,errors=day.integrations.filter(i=>i.status==='error').length;
 const decisions=day.approvals.length+day.decisions.length;
 const tileData:Record<string,Tile>={
  '/products':{href:'/products',label:'Товары',help:{id:'workspace-main-menu.5179979d'} as const,icon:Package,tone:'violet',value:product?number(product.value):'—',caption:'товаров в работе',note:'Ассортимент, карточки и качество данных'},
  '/products/new':{href:'/products/new',label:'Новые продукты',help:{id:'workspace-main-menu.9e14ed9f'} as const,icon:Package,tone:'blue',value:'От идеи до запуска',caption:'подготовка новых товаров',note:'Исследования, идеи, разработки и образцы'},
  '/content':{href:'/content',label:'Контент и дизайн',help:{id:'workspace-main-menu.b7fa7ac6'} as const,icon:Palette,tone:'blue',value:'Материалы и оформление',caption:'для всего ассортимента',note:'Карточки, изображения, упаковка и студия',badge:'ИИ'},
  '/sales':{href:'/sales',label:'Продажи',help:{id:'workspace-main-menu.17945298'} as const,icon:TrendingUp,tone:'mint',value:sales?money(sales.value):'WB / Ozon',caption:sales?'выручка за 30 дней':'продажи и покупатели',note:'Динамика продаж, реклама и отзывы',badge:sales?.complete===false?'Данные неполные':undefined,feature:true},
  '/supply':{href:'/supply',label:'Закупки и склад',help:{id:'workspace-main-menu.a5d2e9d6'} as const,icon:Truck,tone:'amber',value:stock?number(stock.value):'Расчёт заказа',caption:stock?'товаров с запасом меньше 21 дня':'планирование закупок',note:'Что заказать и куда отправить товар',badge:stock&&Number(stock.value)>0?'Проверьте запас':undefined},
  '/finance':{href:'/finance',label:'Финансы',help:{id:'workspace-main-menu.61dcf3af'} as const,icon:Wallet,tone:'rose',value:'Прибыль и расходы',caption:'управленческий учёт',note:'Себестоимость, удержания и выплаты'},
  '/team':{href:'/team',label:'Команда',help:{id:'workspace-main-menu.0fe2342c'} as const,icon:Users,tone:'violet',value:team.data?number(team.data.people):'—',caption:'сотрудников',note:team.data?`Ролей с задачами: ${team.data.roles.filter(r=>r.open>0).length}`:team.error?'Сводка недоступна · откройте раздел':'Загружаем сводку команды'},
  '/settings':{href:'/settings',label:'Настройки',help:{id:'workspace-main-menu.7f17c7c6'} as const,icon:Settings,tone:'slate',value:day.integrations.length?`${ready} / ${day.integrations.length}`:'Нет подключений',caption:day.integrations.length?'потоков данных обновлено':'источники ещё не настроены',note:errors?`Нужна проверка загрузок: ${errors}`:day.integrations.length?'Подключения и правила автоматизации':'Настройте источники WB и Ozon',badge:errors?'Есть ошибки':undefined},
 };
 const tiles:Tile[]=[...(user.permissions.includes('tasks.read')&&visible('/tasks?scope=mine')?[{href:'/tasks?scope=mine',label:'Мои задачи',help:{id:'workspace-main-menu.a47c14c1',context:{value:day.tasks.length,unit:'number'}} as const,icon:ListTodo,tone:'primary',value:number(day.tasks.length),caption:'открытых задач',note:day.tasks[0]?.title??'Откройте список или создайте новую задачу',badge:decisions?`Требует решения: ${decisions}`:undefined,feature:true}]:[]),...workspaceSections(user.permissions,user.roles,hiddenModules).map(item=>{const space=workspaceNavigation(item.href,user.permissions,undefined,user.roles,hiddenModules),root=space?workspaceRoot(space.id)??item.href:item.href;const tile=tileData[item.href]??tileData[root];return tile?{...tile,...(tile.href!==item.href?{value:routeFor(item.href)?.label??tile.label,caption:'доступный раздел',note:'Откройте инструменты, доступные вашей роли',badge:undefined}:{}),href:item.href}:undefined;}).filter((item):item is Tile=>!!item)];
 return <section className="fat-main-menu" aria-label="Главное меню разделов">
  <div className="fat-menu-bar"><div><span className="fat-menu-eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</span><HelpHeading as="h2" help={{id:'workspace-main-menu.6f40c8bb'}}>Всё для работы команды</HelpHeading></div><div className="fat-menu-live"><span aria-live="polite"><i aria-hidden="true"/>{refreshError?'Показана последняя сводка':updating||team.isFetching?'Обновляем данные…':`Обновлено ${timestamp(day.generated_at)}`}</span><Button variant="secondary" disabled={updating||team.isFetching} aria-label="Обновить главное меню" onClick={()=>void Promise.allSettled([refresh(),...(user.permissions.includes('team.read')?[team.refetch()]:[])])}><RefreshCw size={16} className={updating||team.isFetching?'fat-menu-spin':undefined} aria-hidden="true"/>Обновить</Button></div></div>
  <nav className="fat-menu-grid" aria-label="Разделы рабочего пространства">{tiles.map((tile,index)=>{
   const Icon=tile.icon;
   return <article key={tile.href} className={`fat-menu-tile fat-menu-${tile.tone}${tile.feature?' fat-menu-feature':''}`} style={{'--tile-delay':`${index*45}ms`} as CSSProperties} data-help-anchor>
    <div className="fat-menu-tile-head"><span className="fat-menu-icon"><Icon size={24} aria-hidden="true"/></span><span className="fat-menu-label"><Link href={tile.href} className="fat-menu-card-link" aria-label={`Открыть раздел: ${tile.label}`}>{tile.label}</Link></span><ArrowUpRight className="fat-menu-arrow" size={21} aria-hidden="true"/></div>
    <div className="fat-menu-tile-metric"><strong key={tile.value} className={`fat-menu-value${/[а-яa-z]/i.test(tile.value)?' fat-menu-value-text':''}`}>{tile.value}</strong><span>{tile.caption}</span></div>
    {tile.badge&&<span className="fat-menu-status">{tile.badge==='ИИ'&&<Sparkles size={12} aria-hidden="true"/>}{tile.badge}</span>}
    <div className="fat-menu-tile-footer"><span title={tile.note}>{tile.note}</span><span className="fat-menu-open">Открыть <ArrowUpRight size={14} aria-hidden="true"/></span></div>
   {tile.help&&<span className="fat-menu-help"><ContextHelp help={tile.help}/></span>}</article>;
  })}</nav>
  <p className="fat-menu-footnote">Нажмите на плитку, чтобы открыть раздел. Сводка обновляется каждые 30 секунд.</p>
 </section>;
}
