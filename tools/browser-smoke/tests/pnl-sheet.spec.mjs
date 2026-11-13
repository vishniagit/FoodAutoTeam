import {test,expect} from '@playwright/test';
import {globSync,mkdirSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {installSheetHarness} from './pnl-sheet-fixture.mjs';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const output=path.join(root,'artifacts/pnl-sheet/screenshots');
const axe=globSync(path.join(root,'node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js'))[0];
const month='2026-10',company='Расходы компании';
const sheet=page=>page.getByRole('region',{name:'Рабочая таблица P&L',exact:true,includeHidden:true});
const row=(page,code)=>sheet(page).locator('tr[data-pnl-sheet-code="'+code+'"]');
const cell=(page,code,month)=>row(page,code).locator('td[data-pnl-sheet-month="'+month+'"]');
const input=(page,code,month)=>row(page,code).locator('input[data-pnl-sheet-month="'+month+'"]');
async function amount(page,code,month,value){await expect.poll(async()=>(await input(page,code,month).inputValue()).replace(',','.')).toBe(value)}
async function click(target){await target.evaluate(node=>node.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'}));await target.click()}
async function login(page){
 await page.goto('/login?next='+encodeURIComponent('/finance/pnl?month='+month));
 await page.getByLabel('Логин',{exact:true}).fill('finance-desktop-pnl');
 await page.getByLabel('Пароль',{exact:true}).fill('Synthetic-finance-management-2026');
 await page.getByRole('button',{name:'Войти',exact:true}).click();
 await expect(page.getByRole('button',{name:'Уведомления',exact:true})).toBeVisible();
 await page.goto('/finance/pnl?month='+month);await expect(sheet(page)).toBeVisible();
}
async function paste(target,text){
 await target.evaluate((node,text)=>{node.focus();const clipboard=new DataTransfer();clipboard.setData('text/plain',text);node.dispatchEvent(new ClipboardEvent('paste',{clipboardData:clipboard,bubbles:true,cancelable:true}))},text);
}
async function fits(page,region=page.locator('section[aria-label="Рабочая таблица P&L"]')){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 const box=await region.boundingBox();expect(box).not.toBeNull();expect(box.x).toBeGreaterThanOrEqual(-1);expect(box.x+box.width).toBeLessThanOrEqual(page.viewportSize().width+1);
 const dialogs=page.getByRole('dialog');
 for(let i=0;i<await dialogs.count();i++){
  const dialog=dialogs.nth(i);if(!await dialog.isVisible())continue;
  const b=await dialog.boundingBox();expect(b.x).toBeGreaterThanOrEqual(-1);expect(b.y).toBeGreaterThanOrEqual(-1);
  expect(b.x+b.width).toBeLessThanOrEqual(page.viewportSize().width+1);expect(b.y+b.height).toBeLessThanOrEqual(page.viewportSize().height+1);
 }
}
async function accessible(page,target){
 expect(axe,'axe-core is required for spreadsheet acceptance').toBeTruthy();await page.addScriptTag({path:axe});
 const result=await target.evaluate(node=>window.axe.run(node,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}));
 expect(result.violations.map(item=>({id:item.id,targets:item.nodes.map(node=>node.target)}))).toEqual([]);
}
async function shot(page,info,label){mkdirSync(output,{recursive:true});await page.screenshot({path:path.join(output,info.project.name+'-'+label+'.png'),fullPage:true})}
async function reachableMobileInput(page,info){
 if(page.viewportSize().width>390)return;
 const target=input(page,'cogs','2026-10');await target.evaluate(node=>node.scrollIntoView({block:'center',inline:'end',behavior:'instant'}));
 const rect=await target.evaluate(node=>{
  const frame=node.closest('[role="region"]'),header=node.closest('tr').querySelector('th'),r=node.getBoundingClientRect(),f=frame.getBoundingClientRect(),h=header.getBoundingClientRect();
  const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2),left=getComputedStyle(header).position==='sticky'?Math.max(f.left,h.right):f.left;
  return{input:r.toJSON(),frame:f.toJSON(),rowHeader:h.toJSON(),visibleInputWidth:Math.max(0,Math.min(r.right,f.right)-Math.max(r.left,left)),centerHitsInput:hit===node,scrollLeft:frame.scrollLeft};
 });
 mkdirSync(output,{recursive:true});writeFileSync(path.join(output,info.project.name+'-active-cell-rect.json'),JSON.stringify(rect,null,2));
 expect(rect.centerHitsInput,'active amount cell must receive pointer events').toBe(true);expect(rect.visibleInputWidth,'full amount input must be visible after horizontal scroll').toBeGreaterThanOrEqual(rect.input.width-2);
 await target.click();await shot(page,info,'active-cell');
}
const inspector=page=>page.getByRole('dialog',{name:/^Статья P&L:/});

test('manager expands sources and stages an exact two-month rectangle before one atomic save',async({page},info)=>{
 test.setTimeout(120000);const state=await installSheetHarness(page),errors=[];page.on('pageerror',error=>errors.push(error.message));await login(page);
 await expect(sheet(page).getByRole('table',{name:'P&L по месяцам',exact:true})).toBeVisible();
 await expect(input(page,'taxes','2026-10')).toHaveValue('');await expect(row(page,'taxes')).not.toContainText('0,00');
 await expect(row(page,'custom:office-detail')).toHaveCount(0);
 await click(sheet(page).getByRole('button',{name:'Раскрыть '+company,exact:true}));await expect(row(page,'custom:office-detail')).toBeVisible();
 await click(cell(page,'company_opex','2026-10').getByRole('button',{name:/^Состав /}));
 await expect(inspector(page)).toBeVisible();await expect(inspector(page).locator('summary').filter({hasText:/^Аренда/})).toBeVisible();
 const rental=inspector(page).locator('details').filter({has:page.locator('summary').filter({hasText:'Аренда'})});
 if(await rental.getAttribute('open')!==null)await click(rental.locator('summary'));
 await click(rental.locator('summary'));
 await expect(inspector(page).getByRole('link',{name:'Учебная аренда офиса',exact:true})).toHaveAttribute('href','/finance/expenses?operation=synthetic-rent-2026-10');
 await expect(inspector(page).locator('summary').filter({hasText:'Команда и офис — без персональной детализации'})).toBeVisible();
 expect(state.breakdowns).toContainEqual({month:'2026-10',code:'company_opex'});await fits(page);await accessible(page,inspector(page));await shot(page,info,'source-structure');
 await inspector(page).getByRole('button',{name:/Закрыть/}).first().click();
 await reachableMobileInput(page,info);

 await input(page,'cogs','2026-10').fill('201,01');await input(page,'cogs','2026-10').press('Enter');expect(state.saves).toEqual([]);
 await paste(input(page,'cogs','2026-09'),'210,25\t220,75\n460,10\t470,20');
 const preview=page.getByRole('dialog',{name:'Вставка диапазона P&L',exact:true});await expect(preview).toBeVisible();
 expect(state.saves).toEqual([]);await expect(input(page,'cogs','2026-09')).not.toHaveValue('210.25');
 await preview.getByRole('checkbox',{name:'Заменить уже внесённые значения',exact:true}).check();
 await click(preview.getByRole('button',{name:'Перенести в черновик',exact:true}));
 await amount(page,'cogs','2026-09','210.25');await amount(page,'cogs','2026-10','220.75');
 await amount(page,'company_opex','2026-09','460.10');await amount(page,'company_opex','2026-10','470.20');
 await click(sheet(page).getByRole('button',{name:'Отменить действие',exact:true}));
 await amount(page,'cogs','2026-09','200.00');await amount(page,'cogs','2026-10','201.01');
 await click(sheet(page).getByRole('button',{name:'Повторить действие',exact:true}));await amount(page,'company_opex','2026-10','470.20');
 await input(page,'cogs','2026-09').focus();await input(page,'cogs','2026-09').press('Shift+ArrowRight');await input(page,'cogs','2026-10').press('Shift+ArrowDown');
 const copied=await input(page,'company_opex','2026-10').evaluate(node=>{const clipboard=new DataTransfer();node.dispatchEvent(new ClipboardEvent('copy',{clipboardData:clipboard,bubbles:true,cancelable:true}));return clipboard.getData('text/plain')});
 expect(copied.replaceAll(',','.')).toBe('210.25\t220.75\n460.10\t470.20');
 await sheet(page).getByLabel('Причина изменений',{exact:true}).fill('Согласовано руководителем: учебная корректировка');
 await fits(page);await shot(page,info,'draft-two-months');expect(state.saves).toEqual([]);
 await click(sheet(page).getByRole('button',{name:'Сохранить изменения',exact:true}));
 await expect(sheet(page).getByRole('status').filter({hasText:/Сохранено:/})).toBeVisible();expect(state.saves).toHaveLength(1);
 const body=state.saves[0];expect(body.mode).toBe('actual');expect(body.request_key).toMatch(/^[a-f0-9-]{36}$/);expect(body.reason).toBe('Согласовано руководителем: учебная корректировка');
 expect(body.months.map(item=>item.month).sort()).toEqual(['2026-09','2026-10']);
 for(const edit of body.months){
  expect(edit.version).toBe(2);expect(edit.source_hash).toBe('a'.repeat(64));
  const codes=Object.fromEntries(edit.lines.map(line=>[line.code,line]));
  expect(codes.cogs).toMatchObject({mode:'replace',amount:edit.month==='2026-09'?'210.25':'220.75',verified:false});
  expect(codes.company_opex).toMatchObject({mode:'replace',amount:edit.month==='2026-09'?'460.10':'470.20',verified:false});
  expect(codes.taxes).toMatchObject({mode:'auto',amount:null});
  if(edit.custom_articles)expect(edit.custom_articles).toContainEqual(expect.objectContaining({article_id:'office-detail',effect:'detail',amount:'100.00'}));
 }
 await click(cell(page,'company_opex','2026-10').getByRole('button',{name:/^Настроить /}));
 await click(inspector(page).getByText('История статьи',{exact:true}));
 await expect(inspector(page).getByText(/local:synthetic-manager/)).toBeVisible();
 await expect(inspector(page).getByText(/Было:.*450/)).toBeVisible();await expect(inspector(page).getByText(/Стало:.*470/)).toBeVisible();
 await inspector(page).getByRole('button',{name:/Закрыть/}).first().click();
 await click(sheet(page).getByRole('button',{name:'История изменений таблицы',exact:true}));
 const history=page.getByRole('dialog',{name:'История изменений таблицы',exact:true});await expect(history).toBeVisible();
 await expect(history.getByText('Тестовый руководитель',{exact:true})).toBeVisible();await expect(history.getByText(body.reason,{exact:true})).toBeVisible();
 await expect(history.getByText(/Было:.*200/).first()).toBeVisible();await expect(history.getByText(/Стало:.*210/).first()).toBeVisible();
 expect(state.unexpected).toEqual([]);expect(errors).toEqual([]);
});

test('version conflict preserves both drafts while a closed month remains frozen',async({page},info)=>{
 const state=await installSheetHarness(page,{rejectSave:true});await login(page);
 await expect(row(page,'cogs').locator('input[data-pnl-sheet-month="2026-08"]')).toHaveCount(0);
 await input(page,'cogs','2026-09').fill('111,22');await input(page,'cogs','2026-10').fill('222,33');
 await sheet(page).getByLabel('Причина изменений',{exact:true}).fill('Учебная проверка конкурентного изменения');
 await click(sheet(page).getByRole('button',{name:'Сохранить изменения',exact:true}));
 await expect(sheet(page).getByText('Версия сентября изменилась. Ваш ввод сохранён.',{exact:true})).toBeVisible();
 await expect(input(page,'cogs','2026-09')).toHaveValue('111,22');await expect(input(page,'cogs','2026-10')).toHaveValue('222,33');
 await expect(sheet(page).getByRole('button',{name:'Сохранить изменения',exact:true})).toBeDisabled();expect(state.saves).toHaveLength(1);
 expect(state.reports['2026-09'].version).toBe(2);expect(state.reports['2026-10'].version).toBe(2);
 await click(sheet(page).getByRole('button',{name:'Раскрыть '+company,exact:true}));
 await click(cell(page,'company_opex','2026-08').getByRole('button',{name:/^Состав /}));
 await expect(inspector(page).getByText(/Историческая детализация недоступна/)).toBeVisible();
 await expect(inspector(page).getByRole('link',{name:'Учебная аренда офиса',exact:true})).toHaveCount(0);
 await fits(page);await shot(page,info,'conflict-keeps-draft');expect(state.unexpected).toEqual([]);
});

test('working plan and forecast use separate versions while the approved plan remains unchanged',async({page},info)=>{
 const state=await installSheetHarness(page);await login(page);
 const mode=sheet(page).getByRole('combobox',{name:'Данные таблицы',exact:true});
 await mode.selectOption('budget');await amount(page,'sales','2026-09','1200.00');
 await input(page,'sales','2026-09').fill('1234,56');await input(page,'sales','2026-10').fill('2345,67');
 await sheet(page).getByLabel('Причина изменений',{exact:true}).fill('Учебное уточнение рабочего плана');
 await click(sheet(page).getByRole('button',{name:'Сохранить изменения',exact:true}));
 await expect(sheet(page).getByRole('status').filter({hasText:/Сохранено:/})).toBeVisible();expect(state.saves).toHaveLength(1);
 const plan=state.saves[0];expect(plan.mode).toBe('budget');expect(plan.months.map(item=>item.month).sort()).toEqual(['2026-09','2026-10']);
 for(const edit of plan.months){expect(edit.budget_version).toBe(3);expect(edit.lines).toContainEqual({code:'sales',amount:edit.month==='2026-09'?'1234.56':'2345.67'});expect(state.reports[edit.month].budget.approved.lines.sales).toBe('1100.00')}
 await mode.selectOption('forecast');await amount(page,'sales','2026-09','1300.00');
 await input(page,'sales','2026-09').fill('1400,08');await input(page,'sales','2026-10').fill('1500,09');
 await sheet(page).getByLabel('Причина изменений',{exact:true}).fill('Учебное уточнение прогноза');
 await click(sheet(page).getByRole('button',{name:'Сохранить изменения',exact:true}));
 await expect.poll(()=>state.saves.length).toBe(2);const forecast=state.saves[1];expect(forecast.mode).toBe('forecast');expect(forecast.request_key).not.toBe(plan.request_key);
 for(const edit of forecast.months){expect(edit.version).toBe(1);expect(edit.source_proof).toBe('f'.repeat(64));expect(edit.lines).toContainEqual({code:'sales',amount:edit.month==='2026-09'?'1400.08':'1500.09'});expect(state.reports[edit.month].rows.find(row=>row.code==='sales').amount).toBe('1000.00');expect(state.reports[edit.month].budget.approved.lines.sales).toBe('1100.00')}
 await amount(page,'sales','2026-09','1400.08');
 await expect(row(page,'sales').locator('input[data-pnl-sheet-month="2026-08"]')).toHaveCount(0);await fits(page);await shot(page,info,'plan-forecast');expect(state.unexpected).toEqual([]);
});

test('uncertain save retries the same receipt and respects a month closed before the reply',async({page},info)=>{
 const state=await installSheetHarness(page,{uncertainSave:true});await login(page);
 await input(page,'cogs','2026-10').fill('321,09');await sheet(page).getByLabel('Причина изменений',{exact:true}).fill('Учебная проверка потерянного подтверждения');
 await click(sheet(page).getByRole('button',{name:'Сохранить изменения',exact:true}));
 await expect(sheet(page).getByText('Сервер мог сохранить изменения. Черновик и ключ запроса сохранены; повтор проверит тот же результат.',{exact:true})).toBeVisible();
 expect(state.saves).toHaveLength(1);expect(state.reports['2026-10'].version).toBe(3);await expect(cell(page,'cogs','2026-10').locator('input:enabled')).toHaveCount(0);
 await expect(cell(page,'cogs','2026-10')).toContainText(/321[,.]09/);
 state.reports['2026-10'].status='closed';state.reports['2026-10'].can_write=false;
 await click(sheet(page).getByRole('button',{name:'Проверить результат сохранения',exact:true}));
 await expect(sheet(page).getByRole('status').filter({hasText:/Сохранено:/})).toBeVisible();expect(state.saves).toHaveLength(2);expect(state.saves[1]).toEqual(state.saves[0]);
 expect(state.reports['2026-10'].version).toBe(3);expect(state.history).toHaveLength(1);await expect(input(page,'cogs','2026-10')).toHaveCount(0);
 await fits(page);await shot(page,info,'uncertain-receipt');expect(state.unexpected).toEqual([]);
});

test('manager attaches a catalog expense to two months and counts the additional amount once',async({page},info)=>{
 const state=await installSheetHarness(page);await login(page);
 await click(sheet(page).getByRole('button',{name:'Добавить статью',exact:true}));
 const article=page.getByRole('dialog',{name:'Добавить статью в таблицу P&L',exact:true});await expect(article).toBeVisible();
 await article.getByRole('combobox',{name:'Статья из справочника P&L',exact:true}).selectOption('travel-cost');
 await article.getByRole('combobox',{name:'Как учитывать новую статью',exact:true}).selectOption('additional');
 await article.getByRole('checkbox',{name:/сентябрь 2026/}).check();await article.getByRole('checkbox',{name:/октябрь 2026/}).check();
 await click(article.getByRole('button',{name:'Добавить в черновик таблицы',exact:true}));
 await input(page,'custom:travel-cost','2026-09').fill('25,05');await input(page,'custom:travel-cost','2026-10').fill('30,06');
 await expect(cell(page,'net_profit','2026-09')).toContainText(/324[,.]95/);await expect(cell(page,'net_profit','2026-10')).toContainText(/319[,.]94/);
 expect(state.saves).toEqual([]);await sheet(page).getByLabel('Причина изменений',{exact:true}).fill('Учебное добавление отдельного расхода');
 await click(sheet(page).getByRole('button',{name:'Сохранить изменения',exact:true}));
 await expect(sheet(page).getByRole('status').filter({hasText:/Сохранено:/})).toBeVisible();expect(state.saves).toHaveLength(1);
 for(const edit of state.saves[0].months){expect(edit.month).not.toBe('2026-08');expect(edit.custom_articles).toContainEqual(expect.objectContaining({article_id:'travel-cost',effect:'additional',amount:edit.month==='2026-09'?'25.05':'30.06',verified:false}));expect(edit.custom_articles).toContainEqual(expect.objectContaining({article_id:'office-detail',effect:'detail',amount:'100.00'}));expect(state.reports[edit.month].rows.find(row=>row.code==='company_opex').amount).toBe('450.00')}
 await amount(page,'custom:travel-cost','2026-10','30.06');await fits(page);await shot(page,info,'additional-expense');expect(state.unexpected).toEqual([]);
});

test('readonly manager view keeps unknowns and supports click-only help in both themes',async({page},info)=>{
 const state=await installSheetHarness(page,{readonly:true});await login(page);
 await expect(sheet(page).locator('input[data-pnl-sheet-month]:enabled')).toHaveCount(0);
 await expect(row(page,'taxes')).not.toContainText('0,00');
 const save=sheet(page).getByRole('button',{name:'Сохранить изменения',exact:true});if(await save.count())await expect(save).toBeDisabled();
 await sheet(page).getByRole('combobox',{name:'Данные таблицы',exact:true}).selectOption('budget');
 await expect(sheet(page).locator('input[data-pnl-sheet-month]:enabled')).toHaveCount(0);
 await accessible(page,sheet(page));
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>{localStorage.setItem('fat-theme',theme);document.documentElement.setAttribute('data-theme',theme);window.dispatchEvent(new Event('fat-theme-change'))},theme);
  const help=sheet(page).getByRole('button',{name:/Как работать с таблицей P&L/});await help.hover();
  await expect(page.getByRole('dialog',{name:'Как работать с таблицей P&L',exact:true})).toHaveCount(0);await help.click();
  const explanation=page.getByRole('dialog',{name:'Как работать с таблицей P&L',exact:true});await expect(explanation).toBeVisible();
  await fits(page);await accessible(page,explanation);await shot(page,info,'help-'+theme);
  await explanation.getByRole('button',{name:'Закрыть',exact:true}).click();
 }
 expect(state.saves).toEqual([]);expect(state.unexpected).toEqual([]);
});
