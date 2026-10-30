import {fireEvent,render,screen,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {readdirSync} from 'node:fs';
import {join} from 'node:path';
import {workspaceDefinitions,workspaceNavigation,workspaceRoute,isWorkspaceMenu} from '../lib/workspaceNavigation';
import {workspaceObjects} from '../lib/workspaces';
import {routes,workspaceSections,routeFor} from '../lib/nav';
import {WorkspaceTabs} from '../features/workspace/WorkspaceTabs';
import {WorkspaceNavigationProvider} from '../ui/WorkspaceNavigationContext';
import {Tabs} from '../ui/Tabs';
const location=vi.hoisted(()=>({path:'/products',query:''}));
vi.mock('next/navigation',()=>({usePathname:()=>location.path,useSearchParams:()=>new URLSearchParams(location.query)}));
const permissions=[...new Set(routes.flatMap(route=>route.permission?[route.permission]:[]))];
beforeEach(()=>{location.path='/products';location.query=''});
function staticPages(dir='app/(workspace)',path=''):string[]{return readdirSync(dir,{withFileTypes:true}).flatMap(entry=>entry.isDirectory()&&!entry.name.includes('[')?staticPages(join(dir,entry.name),path+'/'+entry.name):entry.name==='page.tsx'?[path||'/']:[]);}
describe('workspace structure',()=>{
 it('assigns every real static page exactly once and registers its permission',()=>{
  const paths=workspaceDefinitions.filter(space=>space.id!=='home').flatMap(space=>space.groups.flatMap(group=>group.paths));
  expect(new Set(paths).size).toBe(paths.length);
  for(const path of staticPages()){expect(routes.filter(route=>route.href===path),path).toHaveLength(1);expect(workspaceRoute(path),path).toBeTruthy();const redirect=routeFor(path)?.redirectTo;const expected=redirect?(routeFor(redirect)?.href??redirect):(path==='/tasks'?'/tasks?scope=team':path);const ownership=[...workspaceDefinitions.flatMap(space=>space.groups.flatMap(group=>group.paths)),...workspaceObjects.flatMap(object=>object.tabs.filter(tab=>tab.href!==object.href).map(tab=>tab.href))];expect(ownership.filter(href=>href===expected),path).toHaveLength(1);}
 });
 it('keeps preparation tools outside the catalog and resolves detail routes to the nearest page',()=>{
  expect(workspaceRoute('/products/readiness')?.space.id).toBe('products');expect(workspaceRoute('/products/specs')?.space.id).toBe('products');
  expect(workspaceRoute('/sales/prices/promos')?.group.id).toBe('pricing');expect(workspaceRoute('/supply/orders/order-1')?.path).toBe('/supply/orders');
  expect(workspaceRoute('/finance/payouts/register')?.path).toBe('/finance/payouts/register');
 });
 it('uses child-route permissions and removes inaccessible groups',()=>{
  expect(routeFor('/products/costs')?.permission).toBe('finance.read');
  expect(workspaceNavigation('/sales/reviews',['reviews.read'])?.groups.map(group=>group.id)).toEqual(['customers']);
  expect(workspaceNavigation('/sales/reviews',['reviews.read'])?.object?.tabs.some(item=>item.href==='/sales/reviews/templates')).toBe(true);
  expect(workspaceNavigation('/finance',[])?.groups).toBeUndefined();
 });
 it('finds a permitted entry for a workspace even when its overview is unavailable',()=>{
  expect(workspaceSections(['reviews.read']).find(item=>item.label==='Продажи')?.href).toBe('/sales/reviews');
  expect(workspaceSections(['tasks.read']).find(item=>item.label==='Настройки')?.href).toBe('/settings/calendar');
  expect(workspaceSections(['design.read']).find(item=>item.label==='Контент и дизайн')?.href).toBe('/products/cards');
  expect(workspaceSections(['design.read']).some(item=>item.label==='Товары')).toBe(false);
 });
});
describe('shared workspace tabs',()=>{
 it('keeps product and date in the phone section sheet, whose links form guards can cancel',()=>{
  location.path='/finance/calculations';location.query='sku=sku-a&as_of=2026-10-22';render(<WorkspaceTabs permissions={['finance.read']}/>);
  const picker=screen.getByRole("button",{name:"Раздел: Расчётный центр"});
  const panel=document.getElementById(picker.getAttribute('popovertarget')??'')!;expect(panel.getAttribute('popover')).toBe('auto');
  const sheet=within(within(panel).getByRole('navigation',{name:'Раздел: Расчётный центр',hidden:true}));
  const target=sheet.getByRole('link',{name:'Расчёт закупки',hidden:true});
  const navigation=vi.fn((event:Event)=>event.preventDefault());target.addEventListener('click',navigation);
  fireEvent.click(target);
  expect(navigation).toHaveBeenCalledOnce();
  expect(target.getAttribute('href')).toBe('/finance/calculations/procurement?sku=sku-a&as_of=2026-10-22');
  expect(sheet.getByRole('link',{current:'page',hidden:true}).getAttribute('href')).toBe('/finance/calculations?sku=sku-a&as_of=2026-10-22');
 });
 it.each(['/','/tasks','/products','/settings'])('omits cross-page tabs on %s',path=>{
  location.path=path;const {container}=render(<WorkspaceTabs permissions={permissions}/>);expect(container.textContent).toBe('');expect(screen.queryByRole('navigation')).toBeNull();
 });
 it('shows Profit and Structure as finance object tabs without a new sidebar item',()=>{
  location.path='/finance/structure';render(<WorkspaceTabs permissions={permissions}/>);
  const tabs=within(screen.getByRole('navigation',{name:'Вкладки: Финансы'}));
  expect(tabs.getAllByRole('link')).toHaveLength(2);expect(tabs.getByRole('link',{name:'Прибыль'})).toBeTruthy();
  expect(tabs.getByRole('link',{name:'Структура',current:'page'})).toBeTruthy();
  expect(workspaceDefinitions.flatMap(space=>space.groups.flatMap(group=>group.paths))).not.toContain('/finance/structure');
 });
 it('retains all six price tabs and exactly one active object page',()=>{
  location.path='/sales/prices/index';location.query='sku=sku-a';render(<WorkspaceTabs permissions={permissions}/>);
  const tabs=within(screen.getByRole('navigation',{name:'Вкладки: Цены'}));expect(tabs.getAllByRole('link')).toHaveLength(6);
  expect(tabs.getByRole('link',{current:'page'}).textContent).toBe('Индекс Ozon');
  expect(tabs.getByRole('link',{name:'Цены'}).getAttribute('href')).toBe('/sales/prices');
  expect(screen.queryByLabelText('Рабочее пространство: Продажи')).toBeNull();
 });
 it('keeps content object tabs without restoring section navigation',()=>{
  location.path='/products/cards';render(<WorkspaceTabs permissions={permissions}/>);
  expect(screen.getByRole('region',{name:'Объект: Карточки'})).toBeTruthy();
  expect(within(screen.getByRole('navigation',{name:'Вкладки: Карточки'})).getByRole('link',{current:'page'}).getAttribute('href')).toBe('/products/cards');
 });
 it('keeps five review tabs inside one object and marks the exact current page',()=>{
  location.path='/sales/reviews/templates';render(<WorkspaceTabs permissions={['reviews.read']}/>);
  const tabs=within(screen.getByRole('navigation',{name:'Вкладки: Отзывы и вопросы'}));
  expect(tabs.getAllByRole('link')).toHaveLength(5);
  expect(tabs.getByRole('link',{current:'page'}).getAttribute('href')).toBe('/sales/reviews/templates');
 });
 it('replaces legacy page menus once while retaining local entity tabs',()=>{
  expect(isWorkspaceMenu([{href:'/products/sku-a/data'}])).toBe(false);
  render(<WorkspaceNavigationProvider><Tabs active="/sales" items={[{href:'/sales',label:'Старое меню продаж'}]}/><Tabs active="/products/sku-a/data" items={[{href:'/products/sku-a/data',label:'Данные выбранного товара'}]}/></WorkspaceNavigationProvider>);
  expect(screen.queryByRole('link',{name:'Старое меню продаж'})).toBeNull();expect(screen.getByRole('link',{name:'Данные выбранного товара'}).getAttribute('aria-current')).toBe('page');
 });
});
