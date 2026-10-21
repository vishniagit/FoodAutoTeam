import {readdirSync,readFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {expect,it} from 'vitest';
import {routes} from '../lib/nav';
import {instructionHref,knowledgeLink,knowledgeLinks} from '../lib/knowledgeLinks';

it('links every registered page to an existing instruction and stable section key',()=>{
 const folder=resolve(process.cwd(),'../../docs/knowledge/blocks');
 const documents=new Map(readdirSync(folder).filter(file=>file.endsWith('.md')).map(file=>{
  const text=readFileSync(join(folder,file),'utf8');
  return [text.match(/^code: (.+)$/m)![1],new Set([...text.matchAll(/^## .+ \{#([^}]+)\}$/gm)].map(match=>match[1]))];
 }));
 expect(documents.size).toBe(10);
 for(const route of routes){const link=knowledgeLink(route.href);expect(link,route.href).toBeTruthy();expect(documents.get(link!.code)?.has(link!.section),route.href).toBe(true)}
 for(const [path,link] of Object.entries(knowledgeLinks))expect(documents.get(link.code)?.has(link.section),path).toBe(true);
});

it('hides missing, archived, unreadable and incomplete instructions',()=>{
 const document={id:'document',code:'guide-finance',archived:false,readable:true,sections:[{key:'expenses',title:'Расходы',text:'Аренда'}]};
 expect(instructionHref('/finance/expenses?from=2026-10-01',[document])).toBe('/team/knowledge?doc=guide-finance#kb-expenses');
 expect(instructionHref('/finance/expenses',[])).toBeUndefined();
 expect(instructionHref('/finance/expenses',[{...document,archived:true}])).toBeUndefined();
 expect(instructionHref('/finance/expenses',[{...document,readable:false}])).toBeUndefined();
 expect(instructionHref('/finance/expenses',[{...document,sections:[]}])).toBeUndefined();
});
