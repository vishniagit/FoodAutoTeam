import {fireEvent,render,screen,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {readdirSync} from 'node:fs';
import {join} from 'node:path';
import {workspaceDefinitions,workspaceNavigation,workspaceRoute,isWorkspaceMenu} from '../lib/workspaceNavigation';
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
  for(const path of staticPages()){expect(routes.filter(route=>route.href===path),path).toHaveLength(1);if(path!=='/')expect(paths.filter(href=>href===path),path).toHaveLength(1);}
 });
 it('keeps preparation tools outside the catalog and resolves detail routes to the nearest page',()=>{
  expect(workspaceRoute('/products/readiness')?.space.id).toBe('new-products');expect(workspaceRoute('/products/specs')?.space.id).toBe('products');
  expect(workspaceRoute('/sales/prices/promos')?.group.id).toBe('pricing');expect(workspaceRoute('/supply/orders/order-1')?.path).toBe('/supply/orders');
  expect(workspaceRoute('/finance/payouts/register')?.path).toBe('/finance/payouts/register');
 });
 it('uses child-route permissions and removes inaccessible groups',()=>{
  expect(routeFor('/products/costs')?.permission).toBe('finance.read');
  expect(workspaceNavigation('/sales/reviews',['reviews.read'])?.groups.map(group=>group.id)).toEqual(['customers']);
  expect(workspaceNavigation('/sales/reviews',['reviews.read'])?.group.items.some(item=>item.href==='/sales/reviews/templates')).toBe(true);
  expect(workspaceNavigation('/finance',[])?.groups).toBeUndefined();
 });
 it('finds a permitted entry for a workspace even when its overview is unavailable',()=>{
  expect(workspaceSections(['reviews.read']).find(item=>item.label==='Продажи')?.href).toBe('/sales/reviews');
  expect(workspaceSections(['tasks.read']).find(item=>item.label==='Настройки')?.href).toBe('/settings/calendar');
  expect(workspaceSections(['design.read']).find(item=>item.label==='Новые продукты')?.href).toBe('/products/design');
  expect(workspaceSections(['design.read']).some(item=>item.label==='Товары')).toBe(false);
 });
});
describe('shared workspace tabs',()=>{
 it('reveals the complete permitted module map and preserves product context in another group',()=>{
  location.path='/products';location.query='sku=sku-a';render(<WorkspaceTabs permissions={['catalog.read','quality.read','finance.read']}/>);
  const button=screen.getByRole('button',{name:'Все подмодули'});expect(button.getAttribute('aria-expanded')).toBe('false');fireEvent.click(button);
  const map=within(screen.getByRole('region',{name:'Все подмодули: Товары'}));
  expect(map.getByRole('link',{name:'Особенности товара'}).getAttribute('href')).toContain('sku=sku-a');
  fireEvent.click(map.getByRole('link',{name:'Особенности товара'}));expect(button.getAttribute('aria-expanded')).toBe('false');
 });
 it('renders real group links and the complete current group after a direct visit',()=>{
  location.path='/sales/reviews/templates';render(<WorkspaceTabs permissions={permissions}/>);
  const groups=within(screen.getByRole('navigation',{name:'Группы: Продажи'}));
  expect(groups.getByRole('link',{name:'Покупатели'}).getAttribute('aria-current')).toBe('true');expect(groups.getByRole('link',{name:'Цены и продвижение'}).getAttribute('href')).toBe('/sales/prices');
  const pages=within(screen.getByRole('navigation',{name:'Страницы: Продажи'}));expect(pages.getByRole('link',{name:'Шаблоны ответов'}).getAttribute('aria-current')).toBe('page');expect(pages.getByRole('link',{name:'Вопросы покупателей'})).toBeTruthy();
 });
 it('includes task planning and workspaces with one permitted page',()=>{
  location.path='/tasks/templates';render(<WorkspaceTabs permissions={['tasks.read']}/>);
  expect(screen.getByRole('link',{name:'Типовые задачи'}).getAttribute('aria-current')).toBe('page');expect(screen.getByRole('link',{name:'Календарь задач'})).toBeTruthy();expect(screen.queryByRole('link',{name:'Согласования'})).toBeNull();
 });
 it('switches personal and team queues without losing search or view filters',()=>{
  location.path='/tasks';location.query='scope=mine&q=остатки&layout=list&view=overdue';render(<WorkspaceTabs permissions={permissions}/>);
  expect(screen.getByRole('link',{name:'Мои задачи'}).getAttribute('aria-current')).toBe('page');
  const team=new URL(screen.getByRole('link',{name:'Задачи команды'}).getAttribute('href')!,'http://test');expect(team.searchParams.get('scope')).toBe('team');expect(team.searchParams.get('q')).toBe('остатки');expect(team.searchParams.get('layout')).toBe('list');expect(team.searchParams.get('view')).toBe('overdue');
 });
 it('preserves the selected product in creative links and group navigation',()=>{
  location.path='/products/cards';location.query='designSku=sku-a&catalog='+encodeURIComponent('q=печенье&view=table');render(<WorkspaceTabs permissions={permissions}/>);
  const design=new URL(screen.getByRole('link',{name:'Дизайн и фото'}).getAttribute('href')!,'http://test');expect(design.searchParams.get('designSku')).toBe('sku-a');expect(new URLSearchParams(design.searchParams.get('catalog')!).get('q')).toBe('печенье');
  expect(within(screen.getByRole('navigation',{name:'Страницы: Новые продукты'})).getByRole('link',{name:'Контент'}).getAttribute('href')).toContain('sku=sku-a');
 });
 it('derives the SKU from an entity URL without treating static tools as product IDs',()=>{
  location.path='/products/sku-a/data';location.query='q=печенье&view=table';render(<WorkspaceTabs permissions={permissions}/>);
  const catalog=new URL(screen.getByRole('link',{name:'Реестр'}).getAttribute('href')!,'http://test');expect(catalog.searchParams.get('q')).toBe('печенье');expect(catalog.searchParams.get('view')).toBe('table');
  expect(screen.getByRole('link',{name:'Характеристики'}).getAttribute('href')).toContain('sku=sku-a');
 });
 it('replaces legacy page menus once while retaining local entity tabs',()=>{
  expect(isWorkspaceMenu([{href:'/products/sku-a/data'}])).toBe(false);
  render(<WorkspaceNavigationProvider><Tabs active="/sales" items={[{href:'/sales',label:'Старое меню продаж'}]}/><Tabs active="/products/sku-a/data" items={[{href:'/products/sku-a/data',label:'Данные выбранного товара'}]}/></WorkspaceNavigationProvider>);
  expect(screen.queryByRole('link',{name:'Старое меню продаж'})).toBeNull();expect(screen.getByRole('link',{name:'Данные выбранного товара'}).getAttribute('aria-current')).toBe('page');
 });
});
