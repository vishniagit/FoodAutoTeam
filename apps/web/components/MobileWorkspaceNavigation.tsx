'use client';
import {House,MessagesSquare,LayoutGrid} from 'lucide-react';
import type {User} from '../lib/types';
import {Button} from '../ui';
export function MobileWorkspaceNavigation({user,current,section,menuOpen,onNavigate,onMenu}:{user:User;current:string;section:string|null;menuOpen:boolean;onNavigate:(page:string)=>void;onMenu:()=>void}){
 const work=user.permissions.includes('tasks.read')||user.permissions.includes('approvals.read');
 return <nav inert={menuOpen||undefined} className="mobile-workspace-navigation" aria-label="Основная мобильная навигация">
 <Button variant="secondary" type="button" aria-label="Мобильная навигация: обзор" aria-current={!section&&current==='overview'?'page':undefined} onClick={()=>onNavigate('overview')}><House size={24} aria-hidden="true"/><span>Мой день</span></Button>
 {work&&<Button variant="secondary" type="button" aria-label="Мобильная навигация: командная работа" aria-current={!section&&['tasks','approvals'].includes(current)?'page':undefined} onClick={()=>onNavigate('tasks')}><MessagesSquare size={24} aria-hidden="true"/><span>Работа</span></Button>}
 <Button variant="secondary" type="button" aria-label="Мобильная навигация: разделы" aria-expanded={menuOpen} aria-controls="workspace-sidebar" aria-current={section||!['overview','tasks','approvals'].includes(current)?'location':undefined} onClick={onMenu}><LayoutGrid size={24} aria-hidden="true"/><span>Разделы</span></Button>
 </nav>;
}
