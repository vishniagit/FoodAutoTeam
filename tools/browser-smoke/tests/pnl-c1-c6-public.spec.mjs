import {test,expect} from '@playwright/test';
import {readFileSync,globSync,mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const credentials=Object.fromEntries(readFileSync(path.join(root,'.env.ui-check'),'utf8').split(/\r?\n/).filter(line=>line&&line.includes('=')&&!line.startsWith('#')).map(line=>{const index=line.indexOf('=');return [line.slice(0,index),line.slice(index+1).replace(/^['"]|['"]$/g,'')]}));
test('ui-check sees published statement article panel without changing finance data',async({page},info)=>{
 const response=await page.request.post('/api/auth/local/login',{headers:{Origin:'https://slimteam.planner-rm.ru'},data:{login:credentials.UI_CHECK_LOGIN,password:credentials.UI_CHECK_PASSWORD}});expect(response.ok()).toBe(true);
 await page.goto('/finance/expenses?tab=imports&from=2026-10-01&to=2026-10-31');
 const panel=page.getByRole('region',{name:'Статьи из файла без сопоставления',exact:true});await expect(panel).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 const axe=globSync(path.join(root,'node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js'))[0];await page.addScriptTag({path:axe});const result=await page.evaluate(()=>window.axe.run('main',{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}));expect(result.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)}))).toEqual([]);
 const out=path.join(root,'artifacts/pnl-c1-c6-20261108/screenshots-public');mkdirSync(out,{recursive:true});await page.screenshot({path:path.join(out,info.project.name+'-statement.png'),fullPage:true});
});
