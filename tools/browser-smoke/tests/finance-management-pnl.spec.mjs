import {test,expect} from '@playwright/test';
import {globSync,mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const screenshots=path.join(root,'artifacts/finance-management/screenshots');
const axePath=globSync(path.join(root,'node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js'))[0];
const month='2026-10',endpoint='/api/pnl/'+month;
const costLabel='Себестоимость проданного товара';
const amount=(page,label=costLabel)=>page.getByLabel(label+' — ручная сумма, ₽ за месяц',{exact:true});
const row=(page,code)=>page.locator('[data-pnl-code="'+code+'"]');
const card=(page,label=costLabel)=>page.getByRole('complementary',{name:'Статья: '+label,exact:true});
const cents=value=>{const negative=value.startsWith('-'),[whole,fraction='']=value.replace(/^[-+]/,'').split('.');const result=BigInt(whole)*100n+BigInt(fraction.padEnd(2,'0'));return negative?-result:result};
const decimal=value=>{const negative=value<0n,abs=negative?-value:value;return (negative?'-':'')+(abs/100n)+'.'+String(abs%100n).padStart(2,'0')};
const digits=value=>value.replace(/\s/g,'').replace('−','-');
const formatted=value=>{const negative=value.startsWith('-'),[whole,fraction='']=value.replace(/^-/,'').split('.');return (negative?'-':'')+whole+','+fraction.padEnd(2,'0')};
async function getReport(page){const response=await page.request.get(endpoint);expect(response.ok()).toBe(true);return response.json()}
function payload(report){
 return {version:report.version,source_hash:report.source_hash,settings:report.settings,lines:report.rows.filter(item=>!item.custom).map(item=>({code:item.code,...item.manual,allocation:item.allocation??null})),custom_articles:report.rows.filter(item=>item.custom).map(item=>{const {article_id,catalog_version,effect,amount,source_note,verified,source_proof}=item.custom;return {article_id,catalog_version,effect,amount,source_note,verified,source_proof}})};
}
async function click(locator){await locator.evaluate(node=>node.scrollIntoView({block:'center',behavior:'instant'}));await locator.click()}
async function fits(page){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 const dialog=page.getByRole('dialog');
 if(await dialog.count()){
  const box=await dialog.boundingBox(),viewport=page.viewportSize();expect(box).not.toBeNull();
  expect(box.x).toBeGreaterThanOrEqual(-1);expect(box.y).toBeGreaterThanOrEqual(-1);
  expect(box.x+box.width).toBeLessThanOrEqual(viewport.width+1);expect(box.y+box.height).toBeLessThanOrEqual(viewport.height+1);
  expect(await dialog.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
 }
}
async function accessible(page,selector){
 await fits(page);if(!axePath)throw new Error('axe-core is required for finance P&L acceptance');
 await page.addScriptTag({path:axePath});await page.waitForTimeout(250);
 const result=await page.evaluate(selector=>window.axe.run(selector,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}),selector);
 expect(result.violations.map(item=>({id:item.id,nodes:item.nodes.map(node=>node.target)}))).toEqual([]);
}
async function changeAndSave(page,label,value,note){
 await click(page.getByRole('button',{name:'Основание: '+label,exact:true}));
 await expect(card(page,label)).toBeVisible();
 await amount(page,label).fill(value);await page.getByLabel(label+' — документ или основание',{exact:true}).fill(note);
 const verified=page.getByLabel('Сумма проверена по указанному источнику',{exact:true});await verified.check();
 const response=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint&&response.request().method()==='PUT');
 await click(page.getByRole('button',{name:'Сохранить и пересчитать',exact:true}));
 const saved=await response;expect(saved.ok(),await saved.text()).toBe(true);await expect(page.getByText('Сохранено. Итоги пересчитаны.',{exact:true}).last()).toBeVisible();
 return saved.json();
}
async function paste(page,text){
 await amount(page).evaluate((node,text)=>{const clipboard=new DataTransfer();clipboard.setData('text/plain',text);node.dispatchEvent(new ClipboardEvent('paste',{clipboardData:clipboard,bubbles:true,cancelable:true}))},text);
}
async function enterManual(page){
 await page.goto('/finance/pnl/manual?month='+month);await expect(page.getByRole('heading',{name:'Отчёт за месяц',exact:true})).toBeVisible();
 await page.getByRole('combobox',{name:'Статус статей',exact:true}).selectOption('all');
}

test('actual P&L draft, source evidence, import, fixed plan and separate forecast',async({page},info)=>{
 test.setTimeout(180000);page.setDefaultTimeout(15000);await page.emulateMedia({reducedMotion:'reduce'});
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.goto('/login?next='+encodeURIComponent('/finance/pnl?month='+month+'&layout=classic'));
 await page.getByLabel('Логин',{exact:true}).fill('finance-'+info.project.name+'-pnl');
 await page.getByLabel('Пароль',{exact:true}).fill('Synthetic-finance-management-2026');
 await page.getByRole('button',{name:'Войти',exact:true}).click();
 await page.waitForURL('**/finance/pnl?month='+month+'&layout=classic');
 await page.goto('/finance/pnl?month='+month+'&layout=classic');
 await expect(page.getByRole('heading',{name:'Отчёт за месяц',exact:true})).toBeVisible({timeout:45000});
 let observed=await getReport(page);expect(observed.month).toBe(month);expect(observed.can_transition).toBe(true);

 await test.step('immediate draft calculation, evidence card, exact save and stale version refusal',async()=>{
  await click(page.getByRole('button',{name:'Редактировать',exact:true}));
  const cost=observed.rows.find(item=>item.code==='cogs'),next=decimal(cents(cost.manual.amount)+11n);
  await click(page.getByRole('button',{name:'Основание: '+costLabel,exact:true}));
  await amount(page).fill(next);await expect(card(page)).toBeVisible();await expect(card(page)).toHaveAccessibleName('Статья: '+costLabel);
  const sales=observed.rows.find(item=>item.code==='sales'),gross=decimal(cents(sales.amount)-cents(next));
  await expect.poll(async()=>digits(await page.locator('[data-pnl-total=gross_profit]').innerText())).toContain(formatted(gross));
  expect((await getReport(page)).version).toBe(observed.version);
  await page.getByLabel(costLabel+' — документ или основание',{exact:true}).fill('Учебный акт браузера '+info.project.name+' v'+observed.version);
  await accessible(page,'[data-ui=pnl-line-card]');
  await page.evaluate(()=>{localStorage.setItem('fat-theme','dark');document.documentElement.setAttribute('data-theme','dark');window.dispatchEvent(new Event('fat-theme-change'))});
  await accessible(page,'[data-ui=pnl-line-card]');
  await page.evaluate(()=>{localStorage.setItem('fat-theme','light');document.documentElement.setAttribute('data-theme','light');window.dispatchEvent(new Event('fat-theme-change'))});
  const old=payload(observed);
  observed=await changeAndSave(page,costLabel,next,'Учебный акт браузера '+info.project.name+' v'+observed.version);
  expect(observed.rows.find(item=>item.code==='cogs').amount).toBe(next);expect(observed.rows.find(item=>item.code==='cogs').manual.source_proof).toBe(observed.rows.find(item=>item.code==='cogs').auto.basis_hash);
  const stale=await page.request.put(endpoint,{headers:{Origin:'http://127.0.0.1:3117'},data:old});expect(stale.status()).toBe(409);expect((await getReport(page)).version).toBe(observed.version);
  await fits(page);
 });

 await test.step('range validation and reviewed paste affect only the intended article',async()=>{
  const before=await getReport(page),cost=before.rows.find(item=>item.code==='cogs'),next=decimal(cents(cost.amount)+2n);
  await paste(page,'не сумма\tУчебный неверный диапазон');
  let dialog=page.getByRole('dialog',{name:'Предпросмотр диапазона',exact:true});await expect(dialog).toBeVisible();await expect(dialog).toContainText('Сумма не распознана');
  await expect(dialog.getByRole('button',{name:'Перенести в черновик: 0',exact:true})).toBeDisabled();await accessible(page,'[role=dialog]');
  await page.keyboard.press('Escape');await expect(dialog).toHaveCount(0);expect((await getReport(page)).version).toBe(before.version);
  await paste(page,next+'\tУчебный акт диапазона');dialog=page.getByRole('dialog',{name:'Предпросмотр диапазона',exact:true});
  await expect(dialog.getByRole('button',{name:'Перенести в черновик: 1',exact:true})).toBeDisabled();await dialog.getByLabel('Я проверил замену существующих ручных сумм',{exact:true}).check();
  await click(dialog.getByRole('button',{name:'Перенести в черновик: 1',exact:true}));await expect(amount(page)).toHaveValue(next);expect((await getReport(page)).version).toBe(before.version);
  observed=await changeAndSave(page,costLabel,next,'Учебный акт диапазона');
  for(const item of before.rows.filter(item=>item.code!=='cogs'))expect(observed.rows.find(row=>row.code===item.code).amount).toBe(item.amount);
 });

 await test.step('CSV file runs through real preview and remains local until Save',async()=>{
  const before=await getReport(page),next=decimal(cents(before.rows.find(item=>item.code==='cogs').amount)+3n);
  await click(page.getByRole('button',{name:'Вставить из Excel',exact:true}));const dialog=page.getByRole('dialog',{name:'Вставка сумм из таблицы',exact:true});
  await dialog.getByLabel('Или файл XLSX / CSV',{exact:true}).setInputFiles({name:'synthetic-pnl.csv',mimeType:'text/csv',buffer:Buffer.from('Статья;Сумма;Основание\ncogs;'+next+';Учебный акт CSV\n')});
  const apply=dialog.getByRole('button',{name:'Перенести в форму: 1',exact:true});await expect(apply).toBeVisible();await expect(apply).toBeDisabled();expect((await getReport(page)).version).toBe(before.version);
  await accessible(page,'[role=dialog]');await dialog.getByLabel('Я проверил замену существующих ручных сумм',{exact:true}).check();await click(apply);
  await expect(amount(page)).toHaveValue(next);await expect(page.getByLabel('Сумма проверена по указанному источнику',{exact:true})).not.toBeChecked();
  observed=await changeAndSave(page,costLabel,next,'Учебный акт CSV');
 });

 await test.step('own article uses the catalog and contributes exactly once',async()=>{
  await enterManual(page);let before=await getReport(page);const name='Учебная сертификация браузера';
  const catalogResponse=await page.request.get('/api/pnl/articles');expect(catalogResponse.ok()).toBe(true);let entry=(await catalogResponse.json()).items.find(item=>item.name===name&&item.active);
  if(!entry||!before.rows.some(item=>item.custom?.article_id===entry.id)){
   await click(page.getByRole('button',{name:'Добавить статью',exact:true}));const dialog=page.getByRole('dialog',{name:'Собственные статьи P&L',exact:true});
   if(!entry){
    await click(dialog.getByRole('button',{name:'Создать статью в справочнике',exact:true}));await dialog.getByLabel('Название статьи',{exact:true}).fill(name);await dialog.getByRole('combobox',{name:'Основная статья P&L',exact:true}).selectOption('company_opex');
    const created=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/pnl/articles'&&response.request().method()==='POST');await click(dialog.getByRole('button',{name:'Создать в справочнике',exact:true}));const result=await created;expect(result.ok(),await result.text()).toBe(true);entry=await result.json();
   }
   await dialog.getByRole('combobox',{name:'Статья из справочника',exact:true}).selectOption(entry.id);await dialog.getByRole('combobox',{name:'Как учитывать сумму',exact:true}).selectOption('additional');await click(dialog.getByRole('button',{name:'Добавить в черновик месяца',exact:true}));
  }
  const existing=before.rows.find(item=>item.custom?.article_id===entry.id),value=decimal(cents(existing?.amount??'0.00')+1001n);
  await amount(page,name).fill(value);await click(page.getByRole('button',{name:'Основание: '+name,exact:true}));await page.getByLabel(name+' — документ или основание',{exact:true}).fill('Учебный сертификат за октябрь');await page.getByLabel('Сумма проверена и не включена в основной итог',{exact:true}).check();
  const saved=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint&&response.request().method()==='PUT');await click(page.getByRole('button',{name:'Сохранить и пересчитать',exact:true}));const response=await saved;expect(response.ok(),await response.text()).toBe(true);observed=await response.json();
  const own=observed.rows.find(item=>item.custom?.article_id===entry.id);expect(own.amount).toBe(value);expect(own.contributing).toBe(true);expect(own.complete).toBe(true);
  const beforeNet=before.totals.find(item=>item.key==='net_profit').draft_amount,newNet=observed.totals.find(item=>item.key==='net_profit').draft_amount;expect(cents(newNet)).toBe(cents(beforeNet)-1001n);await fits(page);
 });

 await test.step('working plan, head approval and full-month forecast stay separate from fact',async()=>{
  const before=await getReport(page),fact=before.rows.map(item=>[item.code,item.amount]);
  await page.goto('/finance/pnl/plan?month='+month);await expect(page.getByRole('heading',{name:'План на месяц',exact:true})).toBeVisible();
  const plan=decimal(cents(before.budget?.lines.sales??'120000.00')+101n),working=page.getByRole('form',{name:'План P&L',exact:true});
  await working.getByLabel('Выручка от продаж',{exact:true}).fill(plan);const saveBudget=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint+'/budget'&&response.request().method()==='PUT');await click(working.getByRole('button',{name:'Сохранить план',exact:true}));const budgetResponse=await saveBudget;expect(budgetResponse.ok(),await budgetResponse.text()).toBe(true);let planned=await budgetResponse.json();expect(planned.budget.lines.sales).toBe(plan);
  await click(page.getByRole('button',{name:'Утвердить базовый план',exact:true}));const dialog=page.getByRole('dialog',{name:'Утверждение базового плана',exact:true});await dialog.getByLabel('Основание утверждения',{exact:true}).fill('Учебное утверждение октябрь '+info.project.name);await accessible(page,'[role=dialog]');
  const approved=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint+'/budget/approve'&&response.request().method()==='POST');await click(dialog.getByRole('button',{name:'Подтвердить утверждение плана',exact:true}));const approval=await approved;expect(approval.ok(),await approval.text()).toBe(true);planned=await approval.json();expect(planned.budget.approved.lines.sales).toBe(plan);
  const nextPlan=decimal(cents(plan)+202n);await working.getByLabel('Выручка от продаж',{exact:true}).fill(nextPlan);const changed=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint+'/budget'&&response.request().method()==='PUT');await click(working.getByRole('button',{name:'Сохранить план',exact:true}));const changedResponse=await changed;expect(changedResponse.ok(),await changedResponse.text()).toBe(true);planned=await changedResponse.json();expect(planned.budget.lines.sales).toBe(nextPlan);expect(planned.budget.approved.lines.sales).toBe(plan);expect(planned.rows.find(item=>item.code==='sales').plan).toBe(plan);
  await click(page.getByRole('button',{name:'Актуальный прогноз',exact:true}));const forecast=page.getByRole('form',{name:'Прогноз P&L',exact:true}),expected=decimal(cents(before.forecast?.lines.sales??'130000.00')+303n);
  await click(page.getByRole('button',{name:'Подставить факт и согласованные заявки',exact:true}));expect((await getReport(page)).forecast.version).toBe(before.forecast.version);
  await forecast.getByLabel('Выручка от продаж',{exact:true}).fill(expected);await forecast.getByRole('textbox',{name:'Причина изменения прогноза',exact:true}).fill('Учебное изменение ожиданий октября');const forecastSaved=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint+'/forecast'&&response.request().method()==='PUT');await click(forecast.getByRole('button',{name:'Сохранить прогноз',exact:true}));const forecastResponse=await forecastSaved;expect(forecastResponse.ok(),await forecastResponse.text()).toBe(true);observed=await forecastResponse.json();expect(observed.forecast.lines.sales).toBe(expected);expect(observed.budget.approved.lines.sales).toBe(plan);expect(observed.rows.map(item=>[item.code,item.amount])).toEqual(fact);
  await fits(page);
  await page.goto('/finance/pnl/period?month='+month);await expect(page.getByRole('heading',{name:'Динамика по месяцам',exact:true})).toBeVisible();await page.getByRole('combobox',{name:'Показатель динамики',exact:true}).selectOption('forecast');await expect.poll(async()=>digits(await page.getByRole('region',{name:'Статьи по месяцам',exact:true}).innerText())).toContain(formatted(expected));await page.getByRole('combobox',{name:'Показатель динамики',exact:true}).selectOption('plan');await expect.poll(async()=>digits(await page.getByRole('region',{name:'Статьи по месяцам',exact:true}).innerText())).toContain(formatted(plan));await expect(page.getByRole('link',{name:'Скачать факт Excel',exact:true})).toHaveAttribute('href',/\/api\/pnl\/period\/export.xlsx/);await fits(page);
 });

 await enterManual(page);await click(page.getByRole('button',{name:'Основание: '+costLabel,exact:true}));await accessible(page,'[data-ui=pnl-line-card]');await fits(page);
 mkdirSync(screenshots,{recursive:true});await page.screenshot({path:path.join(screenshots,info.project.name+'-pnl.png'),fullPage:true});
 expect(errors).toEqual([]);const actual=await getReport(page);expect(actual.month).toBe(month);expect(actual.rows.find(item=>item.code==='cogs').manual.source_note).toBe('Учебный акт CSV');await info.attach('actual-pnl-'+info.project.name,{body:JSON.stringify(actual,null,2),contentType:'application/json'});
});
