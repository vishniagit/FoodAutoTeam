import {test,expect} from '@playwright/test';
import {globSync,mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const axe=globSync(path.join(root,'node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js'))[0];
const base='/api/v2/finance/cash-ledger';
async function login(page,target){await page.goto('/login?next='+encodeURIComponent(target));await page.getByLabel('Логин',{exact:true}).fill('pnl-browser');await page.getByLabel('Пароль',{exact:true}).fill('Synthetic-pnl-browser-20261109');await page.getByRole('button',{name:'Войти',exact:true}).click();await expect(page.getByRole('button',{name:'Уведомления',exact:true})).toBeVisible();await page.goto(target)}
async function accessible(page,selector='main'){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.addScriptTag({path:axe});
 const result=await page.evaluate(selector=>window.axe.run(selector,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}),selector);
 expect(result.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)}))).toEqual([]);
}
async function shot(page,info,name){const dir=path.join(root,'artifacts/pnl-c1-c6-20261108/screenshots');mkdirSync(dir,{recursive:true});await page.screenshot({path:path.join(dir,info.project.name+'-'+name+'.png'),fullPage:true})}
test('statement article panel and import explanations fit the viewport',async({page},info)=>{
 await login(page,'/finance/expenses?tab=imports&from=2026-10-01&to=2026-10-31');
 const panel=page.getByRole('region',{name:'Статьи из файла без сопоставления',exact:true});await expect(panel).toBeVisible();await expect(panel.getByText('спец вб',{exact:true})).toBeVisible();await accessible(page);await shot(page,info,'statement');
});
test('bank receipt splits into principal and interest without a second bank movement',async({page},info)=>{
 await login(page,'/finance/expenses?from=2026-10-01&to=2026-10-31');
 const before=await (await page.request.get(base+'/analytics?since=2026-10-01&until=2026-10-31')).json();
 const title='Учебное финансирование '+info.project.name;const created=await page.request.post(base,{headers:{Origin:'http://127.0.0.1:3121'},data:{id:crypto.randomUUID(),paid_on:'2026-10-03',period:'2026-10-01',amount:'1000000.00',account:'manual',direction:'in',kind:'financing',category_code:'financing',counterparty:title}});expect(created.ok()).toBe(true);await page.reload();
 await page.getByRole('button',{name:'Действия с операцией: '+title,exact:true}).click();await page.getByRole('menuitem',{name:'Разделить',exact:true}).click();
 const form=page.getByRole('dialog',{name:'Разделить банковскую операцию',exact:true});
 await form.getByLabel('Сумма части 1, ₽').fill('984000');await form.getByLabel('Сумма части 2, ₽').fill('16000');await form.getByLabel('Статья части 2').selectOption('interest');await form.getByLabel('Основание разделения').fill('Учебный подтверждённый разбор');
 await form.getByRole('button',{name:'Проверить разделение'}).click();await expect(form.getByText(/Осталось распределить/)).toBeVisible();await accessible(page,'[role=dialog]');await shot(page,info,'split-preview');
 await form.getByRole('button',{name:'Сохранить разделение'}).click();await expect(form).toHaveCount(0);
 const response=await page.request.get(base+'?since=2026-10-01&until=2026-10-31');const journal=await response.json();const bank=journal.items.find(r=>r.counterparty===title);expect(bank.amount).toBe('1000000.00');expect(bank.source.split.parts).toHaveLength(2);
 const analytics=await (await page.request.get(base+'/analytics?since=2026-10-01&until=2026-10-31')).json();expect(Number(analytics.accrual.financial_expense)-Number(before.accrual.financial_expense)).toBe(16000);
});
test('sales budget previews corrected periods and saves only after confirmation',async({page},info)=>{
 const month=info.project.name==='desktop'?'2026-08':'2026-10',amount=month==='2026-08'?'14925233.00':'12200000.00';
 await login(page,'/finance/pnl/plan?month='+month);await page.getByRole('button',{name:'Бюджет продаж из таблицы'}).click();const dialog=page.getByRole('dialog',{name:'Бюджет продаж из таблицы',exact:true});
 await dialog.getByLabel('Сохранённый план затрат').selectOption('pnl-synthetic');await dialog.getByRole('button',{name:'Предпросмотр сохранённого плана'}).click();await expect(dialog.getByText(/год исправлен по порядку колонок/)).toBeVisible();await accessible(page,'[role=dialog]');await shot(page,info,'sales-preview');
 await dialog.getByRole('button',{name:'Перенести выручку в план '+month}).click();await expect(dialog).toHaveCount(0);await expect(page.locator('#pnl-planning-sales')).toHaveValue(amount);
 await page.getByRole('button',{name:'Сохранить план',exact:true}).click();await expect(page.getByText('План сохранён.',{exact:true})).toBeVisible();expect((await (await page.request.get('/api/pnl/'+month)).json()).budget.lines.sales).toBe(amount);
});
