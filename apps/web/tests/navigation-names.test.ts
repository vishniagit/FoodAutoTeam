import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {describe,expect,it} from 'vitest';
import {routes,routeFor} from '../lib/nav';
import {getPageGuide,pageBreadcrumbs,pageGuides} from '../lib/pageGuides';
import {retainedAllowed,retainedTools,serviceTools} from '../lib/retainedTools';
import {workspaceDefinitions,workspaceObjects} from '../lib/workspaces';
import {primaryNavigationActive,workspaceNavigation,workspaceRoute} from '../lib/workspaceNavigation';
import {EntityHeader} from '../ui';
import {WorkspaceNavigationProvider} from '../ui/WorkspaceNavigationContext';

const permissions=[...new Set(routes.flatMap(route=>route.permission?[route.permission]:[]))];
describe('K1: one navigation name and owner per page',()=>{
 it.each(routes)('$href has only a section or declared object as its page parent',route=>{
  const parent=pageBreadcrumbs(route.href,permissions).at(-2);
  if(parent)expect([...workspaceDefinitions.map(space=>space.label),...workspaceObjects.map(object=>object.label)],route.href).toContain(parent.label);
 });
 it('keeps both control pages directly inside Tasks',()=>{
  expect(pageBreadcrumbs('/operations',permissions).map(c=>c.label)).toEqual(['Главная','Задачи','Центр команды']);
  expect(pageBreadcrumbs('/operations/autopilot',permissions).map(c=>c.label)).toEqual(['Главная','Задачи','Автопилот']);
 });
 it.each(routes)('$href: menu, guide, breadcrumb and rendered header use $label',route=>{
  expect(pageGuides[route.href]?.title).toBe(route.label);
  expect(getPageGuide(route.href).title).toBe(route.label);
  expect(pageBreadcrumbs(route.href,permissions).at(-1)?.label).toBe(route.label);
  const markup=renderToStaticMarkup(createElement(WorkspaceNavigationProvider,{pageTitle:getPageGuide(route.href).title},createElement(EntityHeader,{title:'Прежнее длинное название',description:'Пояснение страницы'})));
  expect(markup).toContain('<h1>'+route.label+'</h1>');
  expect(markup).toContain('Пояснение страницы');expect(markup).not.toContain('Прежнее длинное название');
 });
 it('assigns every menu destination once, including home and both task scopes',()=>{
  const paths=workspaceDefinitions.flatMap(space=>space.groups.flatMap(group=>group.paths));
  expect(new Set(paths).size).toBe(paths.length);
  expect(workspaceDefinitions.find(space=>space.id==='home')?.groups.flatMap(group=>group.paths)).toEqual(['/']);
  for(const route of routes)expect(workspaceRoute(route.href),route.href).toBeTruthy();
  for(const object of workspaceObjects)for(const tab of object.tabs)expect(workspaceRoute(tab.href)?.path,tab.href).toBe(object.href);
  for(const href of ['/operations','/operations/autopilot']){
   expect(workspaceRoute(href)?.space.id).toBe('tasks');
   expect(workspaceRoute(href)?.group.label).toBe('Контроль');
  }
 });
 it('selects one task queue and never home or calendar as its sibling',()=>{
  const links=['/','/tasks?scope=mine','/tasks?scope=team','/tasks/calendar'];
  for(const scope of ['mine','team']){
   const params=new URLSearchParams('scope='+scope+'&q=проверка');
   expect(links.filter(href=>primaryNavigationActive(href,'/tasks',params))).toEqual(['/tasks?scope='+scope]);
   expect(workspaceNavigation('/tasks',permissions,params)?.active).toBe('/tasks?scope='+scope);
   expect(routeFor('/tasks?scope='+scope+'&view=open')?.label).toBe(scope==='mine'?'Мои задачи':'Задачи команды');
  }
  expect(workspaceNavigation('/tasks',permissions)?.active).toBe('/tasks?scope=team');
  expect(links.filter(href=>primaryNavigationActive(href,'/tasks/calendar',new URLSearchParams()))).toEqual(['/tasks/calendar']);
 });
 it('has one prices menu entry and five accessible object tabs',()=>{
  const navigation=workspaceNavigation('/sales/price-effect',permissions)!;
  expect(navigation.group.items.map(item=>item.href)).toEqual(['/sales/prices','/sales/ads']);
  expect(navigation.active).toBe('/sales/prices');
  expect(navigation.object?.tabs.map(tab=>tab.label)).toEqual(['Цены','Изменение цены','Индекс Ozon','Акции WB','Цена и продажи']);
  expect(getPageGuide('/finance/unit').title).toBe('Юнит-экономика');
 });
 it('uses each object name in the menu and breadcrumbs while its tab names the page',()=>{
  for(const object of workspaceObjects)for(const tab of object.tabs){
   const navigation=workspaceNavigation(tab.href,permissions)!;
   expect(navigation.group.items.find(item=>item.href===navigation.active)?.label).toBe(object.label);
   expect(pageBreadcrumbs(tab.href,permissions).some(crumb=>crumb.label===object.label)).toBe(true);
   expect(getPageGuide(tab.href).title).toBe(tab.label);
  }
  expect(workspaceObjects.find(object=>object.label==='Карточки')?.tabs.map(tab=>tab.label)).toEqual(['Материалы','Создание с ИИ']);
 });
 it('keeps cards accessible to designers without content permissions',()=>{
  const navigation=workspaceNavigation('/products/cards',['design.read'])!;
  expect(navigation.group.label).toBe('Контент и дизайн');
  expect(navigation.group.items.map(item=>item.href)).toEqual(['/products/cards','/products/editor','/products/design']);
  expect(navigation.active).toBe('/products/cards');
  expect(navigation.object?.tabs.map(tab=>tab.href)).toEqual(['/products/cards']);
 });
 it('catalogs 49 real tools in Settings while preserving all 86 original entry points',()=>{
  expect(serviceTools).toHaveLength(49);
  expect(retainedTools.filter(tool=>!tool.retained)).toHaveLength(37);
  const settings=workspaceDefinitions.find(space=>space.id==='settings')!;
  expect(settings.groups.find(group=>group.id==='tools')?.label).toBe('Служебные инструменты');
  for(const tool of serviceTools)expect(workspaceRoute(tool.href)?.space.id,tool.href).toBe('settings');
  expect(workspaceRoute('/products/designer')?.space.id).toBe('settings');
  expect(workspaceDefinitions.find(space=>space.id==='new-products')?.groups.flatMap(group=>group.paths)).not.toContain('/products/designer');
  const access=retainedTools.find(tool=>tool.id==='access-policies')!;
  expect(retainedAllowed(access,{permissions:['team.write'],roles:[]})).toBe(false);
  expect(retainedAllowed(access,{permissions:['team.write'],roles:['admin']})).toBe(true);
  expect(workspaceNavigation('/tools/access-policies',['team.write'],undefined,['admin'])?.active).toBe('/settings/access');
 });
 it('preserves object-specific titles outside a named page',()=>{
  const markup=renderToStaticMarkup(createElement(WorkspaceNavigationProvider,null,createElement(EntityHeader,{title:'Гранола с орехами'})));
  expect(markup).toContain('<h1>Гранола с орехами</h1>');
 });
});
