'use client';
import {useLayoutEffect,useRef} from 'react';
import {ArrowUpRight,ContactRound,Palette,Clock,Bell,ShieldCheck,KeyRound} from 'lucide-react';
import type {User} from '../lib/types';
import './WorkspaceShortcuts.css';

export function WorkspaceShortcuts({user,onNavigate}:{user:User;onNavigate:(id:string)=>void}){
 const latest=useRef(user);useLayoutEffect(()=>{latest.current=user;},[user]);
 const can=(permission:string)=>user.permissions.includes(permission);
 const items=[
  {icon:ContactRound,id:'crm',title:'CRM',description:'Клиенты, сделки и следующие действия команды.',action:'Открыть CRM',visible:()=>can('crm.read')},
  {icon:Palette,id:'designer',title:'Студия дизайнера',description:'Изображения товара, варианты и согласование материалов.',action:'Открыть студию дизайнера',visible:()=>can('design.read')},
  {icon:Clock,id:'automatic-capture',title:'Автоматические отчёты',description:'Настройте периодические снимки показателей. Расписание включается вручную.',action:'Настроить автоматические отчёты',visible:()=>can('tasks.read')},
  {icon:Bell,id:'personal-delivery',title:'Личная очередь',description:user.demo?'Для личной доставки нужна индивидуальная учётная запись.':'Уведомления по вашим задачам с учётом времени доставки.',action:'Открыть личную очередь',visible:()=>can('notifications.read')},
  {icon:ShieldCheck,id:'pii-lifecycle',title:'Хранение данных',description:'Проверьте связанные записи и недостающие сведения о сроках хранения.',action:'Проверить хранение данных',visible:()=>can('reviews.read')||can('crm.read')},
  {icon:KeyRound,id:'access-policies',title:'Политики доступа',description:'Права сотрудников, ограничения и история изменений.',action:'Открыть политики доступа',visible:()=>user.roles.includes('admin')&&can('team.write')},
 ].filter(item=>item.visible());
 if(!items.length)return null;
 return <section className="workspace-shortcuts" aria-label="Быстрые переходы"><div className="shortcut-section-heading"><div><span className="eyebrow">ОТ ПОКАЗАТЕЛЕЙ К ДЕЙСТВИЮ</span><h2>Рабочие инструменты</h2></div><p>Доступно для вашей роли</p></div><div className="workspace-shortcuts-grid">{items.map(item=><article className="panel" key={item.id}><span className="shortcut-icon"><item.icon size={22} aria-hidden="true"/></span><h3>{item.title}</h3><p>{item.description}</p><button className="fat-button fat-button-secondary secondary" onClick={()=>{if(latest.current===user&&item.visible())onNavigate(item.id);}}>{item.action}<ArrowUpRight size={15} aria-hidden="true"/></button></article>)}</div></section>;
}
