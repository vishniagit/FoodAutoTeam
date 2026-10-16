'use client';
import {House,MessagesSquare,LayoutGrid} from 'lucide-react';
import type {User} from '../lib/types';
export function MobileWorkspaceNavigation({user,current,section,menuOpen,onNavigate,onMenu}:{user:User;current:string;section:string|null;menuOpen:boolean;onNavigate:(page:string)=>void;onMenu:()=>void}){
 const work=user.permissions.includes('tasks.read')||user.permissions.includes('approvals.read');
 return <nav inert={menuOpen||undefined} className="mobile-workspace-navigation" aria-label="Основная мобильная навигация">
 <button className="fat-button fat-button-secondary" type="button" aria-label="Мобильная навигация: обзор" aria-current={!section&&current==='overview'?'page':undefined} onClick={()=>onNavigate('overview')}><House size={24} aria-hidden="true"/><span>Мой день</span></button>
 {work&&<button className="fat-button fat-button-secondary" type="button" aria-label="Мобильная навигация: командная работа" aria-current={!section&&['tasks','approvals'].includes(current)?'page':undefined} onClick={()=>onNavigate('tasks')}><MessagesSquare size={24} aria-hidden="true"/><span>Работа</span></button>}
 <button className="fat-button fat-button-secondary" type="button" aria-label="Мобильная навигация: разделы" aria-expanded={menuOpen} aria-controls="workspace-sidebar" aria-current={section||!['overview','tasks','approvals'].includes(current)?'location':undefined} onClick={onMenu}><LayoutGrid size={24} aria-hidden="true"/><span>Разделы</span></button>
 </nav>;
}
