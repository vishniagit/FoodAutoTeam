import {readFileSync,readdirSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join,relative} from 'node:path';
import {expect,it} from 'vitest';
import {serviceTools} from '../lib/retainedTools';

type Fragment={text:string;line:number};
const requireTool=createRequire(join(process.cwd(),'../../tools/lint/package.json'));
const {visibleFragments}=requireTool('./ui-copy.cjs') as {visibleFragments:(source:string,fileName?:string)=>Fragment[]};
const web=process.cwd();
const forbidden=/Поставить задачу|Новая задача|\bSKU\b|\bworker\b|\bHeartbeat\b|\bUUID\b|\bSHA256\b|\bDRY\b|Magic\s*Plus|Бюджеты AI|Диагностика API|Маппинг финансовых статей|Codex · запускается автоматически|Перейти|Посмотреть/iu;
function walk(dir:string):string[]{return readdirSync(dir,{withFileTypes:true}).flatMap(entry=>entry.isDirectory()?walk(join(dir,entry.name)):/\.tsx?$/.test(entry.name)?[join(dir,entry.name)]:[])}
it('applies the glossary to visible copy in the owned screens and tool directory',()=>{
 const files=['components','features/autopilot','features/discovery','features/packaging'].flatMap(dir=>walk(join(web,dir))).concat(['features/workspace/MyDay.tsx','features/workspace/TodayMetrics.tsx','features/workspace/DayTasks.tsx','features/workspace/MainMenu.tsx','features/workspace/Brief.tsx','features/tasks/QuickTaskCreate.tsx','features/products/ProductTask.tsx','lib/retainedTools.ts','lib/nav.ts','lib/pageGuides.ts'].map(file=>join(web,file)));
 const violations=files.flatMap(file=>visibleFragments(readFileSync(file,'utf8'),file).filter(fragment=>forbidden.test(fragment.text)).map(fragment=>`${relative(web,file)}:${fragment.line}: ${fragment.text.trim()}`));
 expect(violations).toEqual([]);
});
it('recognizes visible labels and conditional text while excluding API values and form keys',()=>{
 const source=`const labels={heartbeat_stale_seconds:'Heartbeat устарел'};
 api('/v2/SKU/worker','POST',{title:'Новая задача',name:'SKU',mode:'DRY'});
 const view=<><input name="SKU" value="DRY"/><button title="Посмотреть">{ready?'Перейти':'Открыть'}</button></>;
 notify('Поставить задачу');`;
 const fragments=visibleFragments(source).map(fragment=>fragment.text);
 expect(fragments).toEqual(expect.arrayContaining(['Heartbeat устарел','Посмотреть','Перейти','Открыть','Поставить задачу']));
 expect(fragments).not.toEqual(expect.arrayContaining(['SKU']));
 expect(fragments).not.toEqual(expect.arrayContaining(['DRY']));
 expect(fragments).not.toEqual(expect.arrayContaining(['Новая задача']));
});
it('uses the same canonical tool names in the directory and glossary',()=>{
 const glossary=readFileSync(join(web,'../../docs/ui-glossary.txt'),'utf8');
 for(const [id,label] of Object.entries({'queue-health':'Очередь обработки','change-reviews':'Проверка цен и рекламы','request-metrics':'Проверка подключений','ai-gateway':'Расходы на ИИ','finance-mapping':'Сопоставление статей'})){
  expect(serviceTools.find(tool=>tool.id===id)?.label).toBe(label);
  expect(glossary).toContain(label);
 }
});
