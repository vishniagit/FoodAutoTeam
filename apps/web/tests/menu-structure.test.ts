import {expect,it,vi} from 'vitest';
import {routes,workspaceSections} from '../lib/nav';
import {workspaceDefinitions,workspaceObjects} from '../lib/workspaces';
import {workspaceNavigation,workspaceRoute} from '../lib/workspaceNavigation';
import {pageBreadcrumbs} from '../lib/pageGuides';

it('bounds every visible group, with the agreed five-group Sales exception',()=>{
 for(const space of workspaceDefinitions){
  expect(space.groups.length,space.id).toBeLessThanOrEqual(space.id==='sales'?5:4);
  for(const group of space.groups)expect(space.id==='settings'&&group.id==='tools'?1:group.paths.length,space.id+'/'+group.id).toBeLessThanOrEqual(7);
 }
 expect(workspaceDefinitions.find(space=>space.id==='sales')?.groups.map(group=>group.label)).toEqual(['Сводка','Аналитика','Цены и реклама','Покупатели','Оптовые клиенты']);
 const paths=workspaceDefinitions.flatMap(space=>space.groups.flatMap(group=>group.paths));
 for(const route of routes){
  if(route.redirectTo||route.href==='/tasks')continue;
  const parent=workspaceObjects.find(object=>object.tabs.some(tab=>tab.href===route.href));
  expect(paths.filter(path=>path===(parent?.href??route.href)),route.href).toHaveLength(1);
 }
});

it.each([
 ['/products/costs','finance','Финансы'],['/team/rules','tasks','Задачи'],['/products/readiness','products','Товары'],
 ['/products/content','content','Контент и дизайн'],['/products/cards','content','Контент и дизайн'],['/products/designer','content','Контент и дизайн'],
])('%s has its new owner and breadcrumb', (href,id,label)=>{
 expect(workspaceRoute(href)?.space.id).toBe(id);
 expect(pageBreadcrumbs(href,['tasks.read','catalog.read','finance.read','content.read','design.read']).map(crumb=>crumb.label)).toContain(label);
});

it.each([
 [['design.read'],'/products/cards'],[['content.read'],'/products/content'],[['design.read','content.read'],'/products/content'],
])('opens a permitted content page for %j',(permissions,href)=>{
 expect(workspaceSections(permissions).find(item=>item.label==='Контент и дизайн')?.href).toBe(href);
 expect(workspaceNavigation(href,permissions)?.id).toBe('content');
 expect(workspaceSections(permissions).some(item=>item.label==='Новые продукты')).toBe(false);
});

it('redirects the new section root while preserving product and period parameters',async()=>{
 vi.doMock('next/navigation',()=>({redirect:(href:string)=>{throw new Error(href)}}));
 const page=await import('../app/(workspace)/content/page');
 await expect(page.default({searchParams:Promise.resolve({sku:'a',from:'2026-10-01',tag:['one','two']})})).rejects.toThrow('/products/content?sku=a&from=2026-10-01&tag=one&tag=two');
 vi.doUnmock('next/navigation');
});
