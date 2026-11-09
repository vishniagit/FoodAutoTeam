import {test,expect} from '@playwright/test';
import {globSync,mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const output=path.join(root,'artifacts/finance-management/screenshots');
const axe=globSync(path.join(root,'node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js'))[0];
const expenseRoot='/api/v2/finance/expense-requests';
const dialog=page=>page.getByRole('dialog',{name:'Заявка на расход',exact:true});

async function login(page,info,area){
 const target=area==='calendar'?'/finance/calendar?since=2026-11-02':'/finance/requests';
 await page.goto('/login?next='+encodeURIComponent(target));
 await page.getByLabel('Логин',{exact:true}).fill('finance-'+info.project.name+'-'+area);
 await page.getByLabel('Пароль',{exact:true}).fill('Synthetic-finance-management-2026');
 await page.getByRole('button',{name:'Войти',exact:true}).click();
 await expect(page.getByRole('button',{name:'Уведомления',exact:true})).toBeVisible();
 await page.goto(target);
}
async function response(page,suffix,method='POST'){
 const result=await page.waitForResponse(result=>new URL(result.url()).pathname.endsWith(suffix)&&result.request().method()===method);
 expect(result.ok(),await result.text()).toBe(true);return result.json();
}
async function readExpense(page,id){const result=await page.request.get(expenseRoot+'/'+id);expect(result.ok(),await result.text()).toBe(true);return result.json()}
async function accessible(page,selector,excluded=[]){
 await page.waitForTimeout(350);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 const region=page.locator(selector);await expect(region).toBeVisible();const box=await region.boundingBox();
 expect(box.x).toBeGreaterThanOrEqual(-1);expect(box.x+box.width).toBeLessThanOrEqual(page.viewportSize().width+1);
 await page.addScriptTag({path:axe});
 const result=await page.evaluate(({selector,excluded})=>window.axe.run({include:[[selector]],exclude:excluded.map(value=>[value])},{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}),{selector,excluded});
 expect(result.violations.map(item=>({id:item.id,nodes:item.nodes.map(node=>node.target)}))).toEqual([]);
}
async function saveScreenshot(page,info,area){mkdirSync(output,{recursive:true});await page.screenshot({path:path.join(output,info.project.name+'-'+area+'.png'),fullPage:true})}

async function allocate(page,requestId,paidOn,amount,stageIndex){
 const pending=response(page,'/payment-options','GET');
 await dialog(page).getByRole('button',{name:'Связать оплату',exact:true}).click();
 const options=await pending,source=options.items.find(item=>item.paid_on===paidOn);expect(source).toBeTruthy();
 await dialog(page).getByRole('combobox',{name:/^Фактический платёж/}).selectOption(source.id);
 await dialog(page).getByLabel('Сумма для этого расхода, ₽',{exact:true}).fill(amount);
 const current=await readExpense(page,requestId);
 await dialog(page).getByRole('combobox',{name:/^Этап графика оплаты/}).selectOption(current.payment_schedule[stageIndex].id);
 await dialog(page).getByLabel('Основание связи',{exact:true}).fill('Оплата по подтверждённой заявке на услуги октября');
 const saved=response(page,'/payments');await dialog(page).getByRole('button',{name:'Связать платёж',exact:true}).click();await saved;
 await expect(dialog(page).getByRole('button',{name:'Обновить заявку',exact:true})).toBeVisible();
}

test('expense approval, advance, accrued fact and balance payment affect P&L exactly once',async({page},info)=>{
 test.setTimeout(120000);const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await login(page,info,'requests');await page.getByRole('button',{name:'Новая заявка',exact:true}).first().click();
 const editor=page.getByRole('dialog',{name:'Новая заявка на расход',exact:true});
 await editor.getByLabel('Название расхода',{exact:true}).fill('Услуги октября — '+info.project.name);
 await editor.getByLabel('Контрагент',{exact:true}).fill('Учебный сервис');
 await editor.getByLabel('Сумма заявки, ₽',{exact:true}).fill('12 000,00');
 await editor.getByRole('combobox',{name:/^Статья P&L/}).selectOption('company_opex');
 await editor.getByLabel('Месяц начисления 1',{exact:true}).fill('2026-10');
 await editor.getByLabel('Дата платежа 1',{exact:true}).fill('2026-09-15');
 await editor.getByLabel('Сумма платежа 1, ₽',{exact:true}).fill('5000');
 await editor.getByRole('button',{name:'Добавить платёж',exact:true}).click();
 await editor.getByLabel('Название платежа 2',{exact:true}).fill('Доплата');
 await editor.getByLabel('Дата платежа 2',{exact:true}).fill('2026-11-02');
 await editor.getByLabel('Сумма платежа 2, ₽',{exact:true}).fill('7000');
 await editor.getByLabel('Документ или основание',{exact:true}).fill('Договор и акт услуг за октябрь2026');
 const createdPromise=response(page,'/expense-requests');await editor.getByRole('button',{name:'Сохранить черновик',exact:true}).click();const created=await createdPromise;
 await expect(dialog(page)).toBeVisible();await expect(dialog(page).getByRole('heading',{name:'Услуги октября — '+info.project.name,exact:true})).toBeVisible();
 expect(created.allocations).toEqual([{month:'2026-10',amount:'12000.00'}]);
 await dialog(page).getByRole('button',{name:'Отправить на согласование',exact:true}).click();
 const submitted=response(page,'/submit');await dialog(page).getByRole('button',{name:'Отправить на согласование',exact:true}).click();await submitted;
 await expect(dialog(page).getByRole('button',{name:'Согласовать расход',exact:true})).toBeVisible();
 await dialog(page).getByRole('button',{name:'Согласовать расход',exact:true}).click();
 await dialog(page).getByLabel('Комментарий или причина',{exact:true}).fill('Расход и график согласованы');
 const approved=response(page,'/decision');await dialog(page).getByRole('button',{name:'Согласовать расход',exact:true}).click();await approved;
 await expect(dialog(page).getByRole('button',{name:'Подтвердить факт расхода',exact:true})).toBeVisible();
 expect((await readExpense(page,created.id)).accruals).toEqual([]);
 await allocate(page,created.id,'2026-09-15','5000',0);
 await expect.poll(async()=>(await readExpense(page,created.id)).paid).toBe('5000.00');
 await dialog(page).getByRole('button',{name:'Обновить заявку',exact:true}).click();
 await dialog(page).getByRole('button',{name:'Подтвердить факт расхода',exact:true}).click();
 await dialog(page).getByLabel('Основание подтверждения факта',{exact:true}).fill('Акт за октябрь проверен, услуги получены');
 const confirmed=response(page,'/confirm');await dialog(page).getByRole('button',{name:'Подтвердить факт расхода',exact:true}).click();await confirmed;
 await expect(dialog(page).getByRole('button',{name:'Создать корректировку',exact:true})).toBeVisible();
 await allocate(page,created.id,'2026-11-02','7000',1);
 await expect.poll(async()=>(await readExpense(page,created.id)).remaining).toBe('0.00');
 const final=await readExpense(page,created.id);expect(final.status).toBe('confirmed');expect(final.paid).toBe('12000.00');expect(final.accruals).toHaveLength(1);
 for(const [month,expected] of [['2026-09','0.00'],['2026-10','12000.00'],['2026-11','0.00']]){
  const report=await page.request.get('/api/pnl/'+month);expect(report.ok(),await report.text()).toBe(true);
  const data=await report.json();expect(data.rows.find(row=>row.code==='company_opex').auto.amount).toBe(expected);
 }
 await accessible(page,'[role=dialog]');await saveScreenshot(page,info,'expense');expect(errors).toEqual([]);
});

test('thirteen week calendar combines manual plans with confirmed opening cash',async({page},info)=>{
 await login(page,info,'calendar');await expect(page.locator('[data-ui=finance-cash-calendar]')).toBeVisible();
 const main=page.locator('[data-ui=finance-cash-calendar]'),weeks=main.locator('[aria-label="Недели календаря"] > details');
 await expect(weeks).toHaveCount(13);
 const report=await page.request.get('/api/v2/finance/management/cash-calendar?since=2026-11-02');expect(report.ok(),await report.text()).toBe(true);const data=await report.json();
 expect(data.opening_balance).toBe('20000.00');expect(data.opening_complete).toBe(true);
 expect(data.weeks[0].income).toBe('5000.00');expect(data.weeks[1].outgoing).toBe('2000.00');
 expect(data.weeks[0].balance).toBe('25000.00');expect(data.weeks[1].balance).toBe('23000.00');
 await expect(main.getByRole('link',{name:'Исполнение расходов',exact:true})).toHaveAttribute('href','/finance/requests?view=execution');
 await expect(weeks.nth(0).locator('summary')).toContainText(/25[\s\u00a0\u202f]000\s*₽/);
 await expect(weeks.nth(1).locator('summary')).toContainText(/23[\s\u00a0\u202f]000\s*₽/);
 const source=data.weeks[0].entries.find(item=>item.href);expect(source).toBeTruthy();
 await expect(weeks.nth(0).getByRole('link',{name:source.label,exact:true})).toHaveAttribute('href',source.href);
 await weeks.nth(1).locator('summary').click();
 expect(data.weeks[0].entries.some(item=>item.confidence==='expected')).toBe(true);
 await accessible(page,'[data-ui=finance-cash-calendar]',['[data-ui=finance-cash-calendar] [data-ui=page-header]']);await saveScreenshot(page,info,'calendar');
});
