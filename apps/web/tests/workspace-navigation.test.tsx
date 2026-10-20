import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {readFileSync} from 'node:fs';
import {Package} from 'lucide-react';
import {WorkspaceNavigation,workspaceGroups,groupForPage,navigationAllowed,type WorkspacePage} from '../components/WorkspaceNavigation';
import {EntityHeader} from '../ui';
import {WorkspaceNavigationProvider} from '../ui/WorkspaceNavigationContext';
import type {User} from '../lib/types';
const user=(permissions:string[]=['tasks.read'],roles=['viewer']):User=>({permissions,roles,role_names:{},demo:true});
const pages:WorkspacePage[]=[{id:'overview',name:'Обзор',icon:Package},{id:'tasks',name:'Задачи',icon:Package},{id:'catalog',name:'Каталог товаров',icon:Package},{id:'crm',name:'CRM',icon:Package,permission:'crm.read'},{id:'finance',name:'Финансы',icon:Package,permission:'finance.read'}];
afterEach(cleanup);
function view(extra:Partial<Parameters<typeof WorkspaceNavigation>[0]>={}){const onNavigate=vi.fn(),onQueryChange=vi.fn();return {...render(<WorkspaceNavigation user={user()} current="overview" query="" onNavigate={onNavigate} onQueryChange={onQueryChange} pages={pages} {...extra}/>),onNavigate,onQueryChange};}
describe('Workspace navigation consolidation',()=>{
 it('keeps task collaboration as the only work entry and finds it by approval keyword',()=>{
  const unified=[...pages,{id:'approvals',name:'Согласования',icon:Package},{id:'notifications',name:'Уведомления',icon:Package}];
  const {rerender,onNavigate}=view({pages:unified});
  expect(screen.queryByRole('button',{name:'Согласования'})).toBeNull();expect(screen.queryByRole('button',{name:'Уведомления'})).toBeNull();
  rerender(<WorkspaceNavigation user={user()} current="overview" query="согласования" onNavigate={onNavigate} onQueryChange={()=>{}} pages={unified}/>);
  fireEvent.click(screen.getByRole('button',{name:'Задачи'}));expect(onNavigate).toHaveBeenCalledWith('tasks');
 });
 it('assigns every actual Home page exactly once to seven groups',()=>{const source=readFileSync('components/Workspace.tsx','utf8');const declared=source.slice(source.indexOf('const pages ='),source.indexOf(';',source.indexOf('const pages =')));const ids=[...declared.matchAll(/id:'([^']+)'/g)].map(m=>m[1]);const assigned=workspaceGroups.flatMap(group=>[...group.pages]);expect(workspaceGroups).toHaveLength(7);expect(new Set(assigned).size).toBe(assigned.length);expect(ids.length).toBeGreaterThan(70);for(const id of ids)expect(assigned.filter(value=>value===id)).toHaveLength(1);});
 it('shows business hub rows instead of dumping all tools',()=>{const {onNavigate}=view();expect(screen.getByRole('button',{name:'Обзор'}).getAttribute('aria-current')).toBe('page');expect(screen.queryByRole('button',{name:'Каталог товаров'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Товары'}));expect(onNavigate).toHaveBeenCalledWith('catalog');expect(screen.queryByRole('button',{name:'CRM'})).toBeNull();});
 it('search reveals matching children across groups only',()=>{view({query:'  каталог  '});expect(screen.getByRole('button',{name:'Каталог товаров'})).toBeTruthy();expect(screen.queryByRole('button',{name:'Задачи'})).toBeNull();});
 it('search never reveals a forbidden match',()=>{view({query:'Финансы'});expect(screen.queryByRole('button',{name:'Финансы'})).toBeNull();expect(screen.getByRole('status').textContent).toContain('Доступные разделы не найдены');});
 it('delegates navigation and controlled search without changing names',()=>{const {onNavigate,onQueryChange}=view();fireEvent.click(screen.getByRole('button',{name:'Командная работа'}));expect(onNavigate).toHaveBeenCalledWith('tasks');fireEvent.change(screen.getByLabelText('Поиск раздела'),{target:{value:'товар'}});expect(onQueryChange).toHaveBeenCalledWith('товар');});
 it('shows current hub tools alongside permanent work navigation',()=>{const nav=vi.fn();const {rerender}=view();rerender(<WorkspaceNavigation user={user()} current="catalog" query="" onNavigate={nav} onQueryChange={()=>{}} pages={pages}/>);expect(screen.getByRole('button',{name:'Каталог товаров'}).getAttribute('aria-current')).toBe('page');expect(screen.getByRole('button',{name:'Командная работа'})).toBeTruthy();});
 it('keeps unknown future pages accessible once in system fallback',()=>{view({current:'future',pages:[...pages,{id:'future',name:'Новый раздел',icon:Package},{id:'future',name:'Повтор',icon:Package}]});expect(groupForPage('future')).toBe('system');expect(screen.getAllByRole('button',{name:'Новый раздел'})).toHaveLength(1);expect(screen.queryByRole('button',{name:'Повтор'})).toBeNull();});
 it('preserves permission OR and admin AND rules',()=>{const page=(id:string):WorkspacePage=>({id,name:id,icon:Package});expect(navigationAllowed(user(['sales.read']),page('content-experiments'))).toBe(true);expect(navigationAllowed(user(['finance.read']),page('order-payments'))).toBe(true);expect(navigationAllowed(user(['crm.read']),page('pii-lifecycle'))).toBe(true);expect(navigationAllowed(user(['catalog.read','procurement.read']),page('supplier-sku-conditions'))).toBe(true);expect(navigationAllowed(user(['suppliers.read']),page('supplier-sku-conditions'))).toBe(false);expect(navigationAllowed(user(['team.write'],['head']),page('access-policies'))).toBe(false);expect(navigationAllowed(user(['team.write'],['admin']),page('access-policies'))).toBe(true);});
 it('removes a formerly allowed child when permissions are mutated',()=>{const actor=user(['crm.read']);const props={user:actor,current:'crm',query:'',onNavigate:vi.fn(),onQueryChange:vi.fn(),pages};const {rerender}=render(<WorkspaceNavigation {...props}/>);expect(screen.getByRole('button',{name:'CRM'})).toBeTruthy();actor.permissions=[];rerender(<WorkspaceNavigation {...props}/>);expect(screen.queryByRole('button',{name:'CRM'})).toBeNull();});
 it('selects primary available hub target and falls back to allowed child',()=>{const privatePages:WorkspacePage[]=[{id:'procurement',name:'Закупки',icon:Package,permission:'procurement.read'},{id:'suppliers',name:'Поставщики',icon:Package,permission:'suppliers.read'},{id:'samples',name:'Образцы',icon:Package,permission:'samples.read'}];const {onNavigate}=view({user:user(['samples.read']),pages:privatePages});fireEvent.click(screen.getByRole('button',{name:'Запасы и снабжение'}));expect(onNavigate).toHaveBeenCalledWith('samples');});
 it('exposes at most four primary tools then an accessible all-tools list',()=>{const ids=['catalog','designer','content','ideas','packaging','food-specs'];const toolPages=ids.map(id=>({id,name:id,icon:Package}));view({current:'catalog',pages:toolPages});expect(screen.queryByRole('button',{name:'packaging'})).toBeNull();fireEvent.click(screen.getByText('Все инструменты Товары'));expect(screen.getByRole('button',{name:'packaging'})).toBeTruthy();expect(screen.getByRole('button',{name:'food-specs'})).toBeTruthy();});
 it('guards a stale click after in-place rights revoke before rerender',()=>{const actor=user(['crm.read']);const {onNavigate}=view({user:actor,current:'crm'});const button=screen.getByRole('button',{name:'Настройки'});actor.permissions=[];fireEvent.click(button);expect(onNavigate).not.toHaveBeenCalled();});

});

it('places shell page actions beside the heading and object navigation after it',()=>{
 const {container}=render(<WorkspaceNavigationProvider pageTitle="Цены" pageActions={<button>Меню страницы</button>} pageTabs={<nav aria-label="Вкладки объекта"/>}><EntityHeader title="Цены"/></WorkspaceNavigationProvider>);
 const heading=screen.getByRole('heading',{level:1});expect(heading.textContent).toBe('Цены');expect(heading.closest('[data-ui=page-header]')?.contains(screen.getByRole('button',{name:'Меню страницы'}))).toBe(true);
 expect(container.querySelector('[data-ui=page-header]')?.nextElementSibling).toBe(screen.getByRole('navigation',{name:'Вкладки объекта'}));
});
