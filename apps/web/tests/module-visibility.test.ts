import {describe,expect,it} from 'vitest';
import {filterModuleCatalog,moduleAncestors,moduleCatalog,moduleProtected,moduleStatistics,moduleVisible,type ModuleNode} from '../lib/moduleVisibility';
import {pageRegistry} from '../lib/navigation/registry';
import {retainedToolEntries} from '../lib/navigation/legacyEntries';
import {routes,workspaceSections} from '../lib/nav';
import {workspaceNavigation} from '../lib/workspaceNavigation';

describe('module ownership and inheritance',()=>{
 it('uses canonical owners across unrelated URL prefixes',()=>{
  expect(moduleVisible('/products/costs?sku=a',['workspace:finance'])).toBe(false);
  expect(moduleVisible('/products/new',['workspace:products'])).toBe(true);
  expect(moduleVisible('/products/editor',['workspace:products'])).toBe(true);
  expect(moduleVisible('/products/editor',['workspace:content'])).toBe(false);
  expect(moduleVisible('/products/a/data',['workspace:products'])).toBe(false);
 });
 it('inherits object settings without hiding sibling modules',()=>{
  expect(moduleVisible('/finance/calculations/costs',['page:/finance/calculations'])).toBe(false);
  expect(moduleVisible('/finance/calculations/costs',['page:/finance/calculations/costs'])).toBe(false);
  expect(moduleVisible('/finance/calculations/economics',['page:/finance/calculations/costs'])).toBe(true);
  expect(moduleVisible('/finance/pnl',['page:/finance'])).toBe(true);
  expect(moduleVisible('/finance/structure',['page:/finance'])).toBe(false);
 });
 it('normalizes legacy addresses and redirect aliases',()=>{
  for(const href of ['/content','/products/content','/tools/content','/legacy/content'])expect(moduleVisible(href,['workspace:content']),href).toBe(false);
  expect(moduleVisible('/finance/wb-fees',['page:/finance/wb'])).toBe(false);
  expect(moduleVisible('/reports/marketplaces',['page:/sales/report'])).toBe(false);
  expect(moduleAncestors('/legacy/sku-matrix')).toEqual(['workspace:products','tool:sku-matrix']);
  expect(moduleVisible('/tools/sku-matrix',['workspace:products'])).toBe(false);
 });
 it('keeps task queues independent from shared task details',()=>{
  const hidden=['page:/tasks?scope=team'];
  expect(moduleVisible('/tasks?view=open',hidden)).toBe(false);
  expect(moduleVisible('/tasks?scope=mine&view=open',hidden)).toBe(true);
  expect(moduleVisible('/tasks/task-a',hidden)).toBe(true);
  expect(moduleVisible('/tasks/task-a',['workspace:tasks'])).toBe(false);
  expect(moduleVisible('/tasks/approvals',['page:/tasks/approvals'])).toBe(false);
 });
 it('keeps recovery routes visible and includes each editable page and tool once',()=>{
  const ids=moduleCatalog().flatMap(function flatten(node):string[]{return [node.id,...node.children.flatMap(flatten)]});
  expect(new Set(ids).size).toBe(ids.length);
  for(const page of pageRegistry.filter(page=>page.href!=='/tasks'&&!page.redirectTo))expect(ids).toContain('page:'+page.href);
  for(const tool of retainedToolEntries.filter(tool=>tool.retained))expect(ids).toContain('tool:'+tool.id);
  const hidden=['workspace:home','workspace:settings','page:/','page:/settings','page:/settings/modules'];
  for(const key of hidden)expect(moduleProtected(key)).toBe(true);
  for(const href of ['/','/settings','/settings/modules'])expect(moduleVisible(href,hidden)).toBe(true);
 });
});

describe('module editor filters and counts',()=>{
 const tree:ModuleNode[]=[{id:'workspace:finance',label:'Финансы',children:[
  {id:'page:/finance/calculations',label:'Расчётный центр',children:[{id:'page:/finance/calculations/costs',label:'Себестоимость',children:[]}]},
  {id:'page:/finance/pnl',label:'P&L',children:[]},
 ]},{id:'workspace:sales',label:'Продажи',children:[{id:'page:/sales',label:'Сводка',children:[]}]}];
 const ids=(nodes:ModuleNode[]):string[]=>nodes.flatMap(node=>[node.id,...ids(node.children)]);
 it('matches words across ancestor labels and leaves while preserving their path',()=>{
  expect(ids(filterModuleCatalog(tree,'финансы себестоимость','all',[],[]))).toEqual(['workspace:finance','page:/finance/calculations','page:/finance/calculations/costs']);
  expect(filterModuleCatalog(tree,'продажи себестоимость','all',[],[])).toEqual([]);
 });
 it('filters inherited hidden and changed rows and counts actual setting changes once',()=>{
  const hidden=['workspace:finance'];
  expect(ids(filterModuleCatalog(tree,'','hidden',hidden,[]))).toEqual(ids([tree[0]]));
  expect(ids(filterModuleCatalog(tree,'','changed',hidden,[]))).toEqual(ids([tree[0]]));
  expect(moduleStatistics(tree,hidden,[])).toEqual({total:4,hidden:3,changed:1});
  expect(filterModuleCatalog(tree,'','changed',hidden,hidden)).toEqual([]);
 });
 it('keeps unchanged ancestors around a changed leaf without including its siblings',()=>{
  const hidden=['page:/finance/calculations/costs'];
  expect(ids(filterModuleCatalog(tree,'','changed',hidden,[]))).toEqual(['workspace:finance','page:/finance/calculations','page:/finance/calculations/costs']);
  expect(moduleStatistics(tree,hidden,[])).toEqual({total:4,hidden:1,changed:1});
 });
 it('counts recovery pages as open even if every editable child was hidden',()=>{
  const home:ModuleNode={id:'workspace:home',label:'Главная',children:[{id:'page:/',label:'Главная',children:[]},{id:'tool:personal-delivery',label:'Уведомления',children:[]}]};
  expect(moduleStatistics([home],['page:/','tool:personal-delivery'])).toEqual({total:2,hidden:1,changed:0});
 });
});

describe('visible navigation',()=>{
 const permissions=[...new Set(routes.flatMap(route=>route.permission?[route.permission]:route.anyPermissions??[]))];
 it('selects a visible fallback root and removes empty sections',()=>{
  const entries=workspaceSections(permissions,['head'],['page:/finance']);
  expect(entries.find(item=>item.label==='Финансы')?.href).toBe('/finance/pnl');
  expect(workspaceSections(permissions,['head'],['workspace:finance']).some(item=>item.label==='Финансы')).toBe(false);
 });
 it('filters object tabs, business tools and individual leaves',()=>{
  const nav=workspaceNavigation('/finance/calculations',permissions,undefined,['head'],['page:/finance/calculations/costs','page:/finance/expenses']);
  expect(nav?.object?.tabs.some(tab=>tab.href==='/finance/calculations/costs')).toBe(false);
  const settings=workspaceNavigation('/settings/tools',permissions,undefined,['admin'],['workspace:finance','tool:sku-matrix']);
  expect(settings?.groups.flatMap(group=>group.items).some(item=>item.href==='/tools/sku-matrix')).toBe(false);
  expect(settings?.groups.flatMap(group=>group.items).filter(item=>item.href.startsWith('/tools/')).every(item=>moduleVisible(item.href,['workspace:finance']))).toBe(true);
 });
});
