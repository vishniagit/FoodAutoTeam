import {expect,it} from 'vitest';
import {pageRegistry,workspaceRegistry,workspaceRoot} from '../lib/navigation/registry';
import {routes,sections,allowed} from '../lib/nav';
import {pageGuides,getPageGuide} from '../lib/pageGuides';
import {knowledgeLinks} from '../lib/knowledgeLinks';
import {workspaceDefinitions,workspaceObjects} from '../lib/workspaces';

it('registers a page name, permissions, ownership, help and instruction together',()=>{
 expect(new Set(pageRegistry.map(page=>page.href)).size).toBe(pageRegistry.length);
 for(const page of pageRegistry){
  const space=workspaceRegistry.find(space=>space.id===page.workspace);expect(space,page.href).toBeTruthy();expect(space?.groups.some(group=>group.id===page.group),page.href).toBe(true);
  expect(pageGuides[page.href].title,page.href).toBe(page.label);expect(page.guide.steps).toHaveLength(3);expect(page.knowledge.code).toMatch(/^guide-/);
  expect(knowledgeLinks[page.href.split('?')[0]],page.href).toEqual(page.knowledge);
  const route=routes.find(route=>route.href===page.href)!;expect(route.label).toBe(page.label);expect(route.permission).toBe(page.permission);expect(route.anyPermissions).toEqual(page.anyPermissions);
  if(page.menuOrder!==undefined)expect(workspaceDefinitions.find(workspace=>workspace.id===page.workspace)?.groups.find(group=>group.id===page.group)?.paths).toContain(page.href);
  if(page.objectHref)expect(workspaceObjects.find(object=>object.href===page.objectHref)?.tabs.find(tab=>tab.href===page.href)?.label).toBe(page.label);
 }
});

it('derives section roots and alternative permissions from their canonical entries',()=>{
 expect(workspaceRoot('new-products')).toBe('/products/new');expect(workspaceRoot('content')).toBe('/content');expect(workspaceRoot('tasks')).toBe('/tasks');
 const content=sections.find(section=>section.href==='/content')!;expect(allowed(content,['design.read'])).toBe(true);expect(allowed(content,['content.read'])).toBe(true);expect(allowed(content,['catalog.read'])).toBe(false);
 expect(getPageGuide('/products/designer').root).toBe('/content');expect(getPageGuide('/tools/designer').root).toBe('/content');
});
