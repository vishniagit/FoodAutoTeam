import {pageRegistry,workspaceRegistry} from './navigation/registry';
import {retainedToolEntries} from './navigation/legacyEntries';

/** Views of an object reuse canonical page names and permissions. */
export const workspaceObjects=pageRegistry.filter(page=>page.objectLabel).sort((a,b)=>a.objectOrder!-b.objectOrder!).map(page=>({
 href:page.href,label:page.objectLabel!,tabs:pageRegistry.filter(tab=>tab.objectHref===page.href).sort((a,b)=>a.tabOrder!-b.tabOrder!).map(tab=>({href:tab.href,label:tab.label})),
}));
export type WorkspaceGroup={id:string;label:string;paths:readonly string[]};
export type WorkspaceDefinition={id:string;label:string;groups:WorkspaceGroup[]};
export const workspaceDefinitions:WorkspaceDefinition[]=workspaceRegistry.map(space=>({id:space.id,label:space.label,groups:space.groups.map(group=>({
 id:group.id,label:group.label,paths:[
  ...pageRegistry.filter(page=>page.workspace===space.id&&page.group===group.id&&page.menuOrder!==undefined).sort((a,b)=>a.menuOrder!-b.menuOrder!).map(page=>page.href),
  ...(space.id==='settings'&&group.id==='tools'?retainedToolEntries.filter(tool=>tool.retained).map(tool=>tool.href):[]),
 ],
}))}));
