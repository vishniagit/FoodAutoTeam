import {test,expect} from '@playwright/test';
import {globSync,mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const axePath=globSync(path.join(root,'node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js'))[0];
const endpoint='/api/v2/settings/telegram-report';
async function login(page){await page.goto('/login?next=%2Fsettings%2Fnotifications%2Ftelegram');await page.getByLabel('Логин',{exact:true}).fill('telegram-preview');await page.getByLabel('Пароль',{exact:true}).fill('Synthetic-telegram-preview-2026');await page.getByRole('button',{name:'Войти',exact:true}).click();await page.waitForURL('**/settings/notifications/telegram')}
async function accessible(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.addScriptTag({path:axePath});const axe=await page.evaluate(()=>window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}));expect(axe.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)}))).toEqual([])}

test('bind code and revoke use the real API without a Telegram transport',async({page},info)=>{
 await login(page);const panel=page.getByRole('region',{name:'Управление в Telegram',exact:true});
 await expect(panel.getByText('Личный чат ещё не привязан.',{exact:true})).toBeVisible();
 const response=page.waitForResponse(r=>r.url().endsWith('/bot/link')&&r.request().method()==='POST');
 await panel.getByRole('button',{name:'Получить код привязки',exact:true}).click();
 const linked=await response;expect(linked.ok(),await linked.text()).toBe(true);
 const issued=await linked.json();expect(issued.command).toMatch(/^\/link [A-Za-z0-9_-]+$/);
 await expect(panel.getByLabel('Команда для личного чата',{exact:true})).toHaveValue(issued.command);
 await accessible(page);mkdirSync('../../artifacts/telegram-menu-browser/screenshots',{recursive:true});
 await page.screenshot({path:'../../artifacts/telegram-menu-browser/screenshots/'+info.project.name+'-link.png',fullPage:true});
 await panel.getByRole('button',{name:'Отменить коды привязки',exact:true}).click();
 await expect(panel.getByLabel('Команда для личного чата',{exact:true})).toHaveCount(0);
 const status=await page.request.get(endpoint+'/bot');expect((await status.json()).linked).toBe(false);
});

test('weekly and monthly scenarios expose exact dates and optional content',async({page},info)=>{
 await login(page);const presets=await page.request.get(endpoint+'/presets');expect(presets.ok()).toBe(true);
 const catalog=(await presets.json()).items;expect(catalog).toHaveLength(7);
 const weekly=catalog.find(row=>row.id==='weekly_comparison');expect(weekly.settings).toMatchObject({period:'previous_week',comparison_mode:'previous_period'});
 await page.getByRole('combobox',{name:'Отчётный период',exact:true}).selectOption('previous_week');
 await page.getByRole('combobox',{name:'С чем сравнивать',exact:true}).selectOption('previous_period');
 await page.getByRole('checkbox',{name:'Количество продаж',exact:true}).check();
 await page.getByRole('checkbox',{name:'Возвраты',exact:true}).check();
 let render=page.waitForResponse(r=>r.url().endsWith('/preview')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Предпросмотр сообщения',exact:true}).click();
 let response=await render;expect(response.ok(),await response.text()).toBe(true);let preview=await response.json();
 expect(new Date(preview.since).getUTCDay()).toBe(1);expect(new Date(preview.until).getUTCDay()).toBe(0);
 expect((Date.parse(preview.since)-Date.parse(preview.previous_since))/86400000).toBe(7);
 expect(preview.external_messages_sent).toBe(0);
 await expect(page.getByRole('region',{name:'Предпросмотр отчёта Telegram',exact:true})).toContainText('Сравнение:');
 await page.getByRole('combobox',{name:'Отчётный период',exact:true}).selectOption('previous_month');
 await page.getByRole('combobox',{name:'Регулярность отчёта',exact:true}).selectOption('monthly');
 await page.getByLabel('Число месяца',{exact:true}).fill('1');
 render=page.waitForResponse(r=>r.url().endsWith('/preview')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Предпросмотр сообщения',exact:true}).click();response=await render;
 expect(response.ok(),await response.text()).toBe(true);preview=await response.json();
 expect(preview.since.endsWith('-01')).toBe(true);expect(new Date(Date.parse(preview.until)+86400000).getUTCDate()).toBe(1);
 await accessible(page);await page.screenshot({path:'../../artifacts/telegram-menu-browser/screenshots/'+info.project.name+'-scenarios.png',fullPage:true});
});
