import type {KnowledgeDocument} from './knowledge';

import {pageRegistry,startInstruction,workspaceRegistry,type KnowledgeLink} from './navigation/registry';
export type {KnowledgeLink} from './navigation/registry';
// Chats reuse the Team guide; keep its tile at the existing Team position.
export const knowledgeBlocks=[startInstruction,...new Map(workspaceRegistry.filter(space=>space.id!=='chats').map(space=>[space.instruction.code,space.instruction])).values()];
export const knowledgeLinks:Record<string,KnowledgeLink>=Object.fromEntries(pageRegistry.filter(page=>!page.href.includes('?')).map(page=>[page.href,page.knowledge]));
export function knowledgeLink(path:string){
 const page=path.split('?')[0];
 return knowledgeLinks[page]??(page.startsWith('/tools/')?{code:'guide-settings',section:'tools'}:undefined);
}
/** Never link an archived document, an inaccessible document or an absent section. */
export function instructionHref(path:string,documents:Pick<KnowledgeDocument,'id'|'code'|'archived'|'readable'|'sections'>[]){
 const link=knowledgeLink(path);return link?knowledgeSectionHref(link,documents):undefined;
}
export function knowledgeSectionHref(link:KnowledgeLink,documents:Pick<KnowledgeDocument,'id'|'code'|'archived'|'readable'|'sections'>[]){
 const document=documents.find(document=>document.code===link.code&&!document.archived&&document.readable&&document.sections.some(section=>section.key===link.section));
 return document?'/team/knowledge?doc='+encodeURIComponent(document.code)+'#kb-'+link.section:undefined;
}
