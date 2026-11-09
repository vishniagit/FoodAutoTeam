import {test,expect} from '@playwright/test';
const index=info=>({desktop:0,tablet:1,mobile:2})[info.project.name];
const month=(info,start=1)=>'2026-'+String(start+index(info)).padStart(2,'0');
async function login(page,route){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForURL('**/');await page.goto(route)}
async function overflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true)}
async function section(page,label){const picker=page.getByRole('region',{name:'Объект: P&L',exact:true}).getByRole('button',{name:/^Раздел:/});if(await picker.isVisible()){await picker.click();await page.getByRole('navigation',{name:'Раздел: P&L',exact:true}).getByRole('link',{name:label,exact:true}).click()}else await page.getByRole('navigation',{name:'Вкладки: P&L'}).getByRole('link',{name:label,exact:true}).click()}
async function read(page,value){const response=await page.request.get('/api/pnl/'+value);expect(response.ok()).toBe(true);return response.json()}
async function fillViaApi(page,value){const current=await read(page,value);const response=await page.request.put('/api/pnl/'+value,{headers:{Origin:new URL(page.url()).origin},data:{version:current.version,source_hash:current.source_hash,settings:{...current.settings,tax_regime:'Тестовый режим',vat_status:'not_payer',delivery_treatment:'included_in_cogs',self_buyouts:'as_source',business_expenses_confirmed:true},lines:current.rows.map(row=>({code:row.code,mode:'replace',amount:row.code==='sales'?'1000.12':row.code==='cogs'?'300.01':'0.00',source_note:'Документ из изолированной проверки',verified:true}))}});expect(response.ok()).toBe(true);return response.json()}
async function details(page,label){await page.getByRole('button',{name:'Основание: '+label,exact:true}).click()}
async function settings(page){const el=page.locator('#pnl-settings');if(!await el.evaluate(el=>el.open))await el.locator('summary').click()}
async function mode(page,label,value){const select=page.getByRole('combobox',{name:label+' — способ заполнения',exact:true});if(!await select.isVisible())await details(page,label);await select.selectOption(value)}
async function save(page){const response=page.waitForResponse(r=>r.url().includes('/api/pnl/')&&r.request().method()==='PUT');await page.getByRole('button',{name:'Сохранить и пересчитать',exact:true}).click();expect((await response).status()).toBe(200);await expect(page.getByRole('status').getByText('Сохранено. Итоги пересчитаны.',{exact:true}).last()).toBeVisible()}

test('read only navigation and real source views stay compact',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await login(page,'/finance/pnl/auto?month=2026-09');await expect(page.getByRole('heading',{name:'Источники',level:1})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Источники сумм',exact:true})).toBeVisible();await expect(page.getByText('Заполнить вручную',{exact:true}).first()).toBeVisible();
 await section(page,'P&L');await expect(page.getByRole('heading',{name:'P&L',level:1})).toBeVisible();
 await section(page,'Закрытие месяца');await expect(page.getByRole('button',{name:'Закрыть месяц',exact:true})).toBeDisabled();await overflow(page);expect(errors).toEqual([]);
 await page.screenshot({path:'artifacts/pnl-browser/readiness-'+info.project.name+'.png'});
});

test('inline inputs keep exact kopecks, documents, filters and manual tax settings',async({page},info)=>{
 test.setTimeout(90000);const value=month(info);await login(page,'/finance/pnl/manual?month='+value);await expect(page.getByRole('heading',{name:'Отчёт за месяц'})).toBeVisible();await settings(page);
 await expect(page.getByLabel('Налоговая ставка, % (если подтверждена)',{exact:true})).toHaveValue('');
 await page.getByRole('combobox',{name:'Статус статей',exact:true}).selectOption('all');const data=await read(page,value);
 for(const row of data.rows){await details(page,row.label);const inline=page.locator('#pnl-details-'+row.code);await inline.getByRole('button',{name:/Подтвердить ноль:/}).click()}
 for(const [code,amount] of [['sales','1000,12'],['cogs','300,01']]){const row=data.rows.find(row=>row.code===code);await page.getByLabel(row.label+' — ручная сумма, ₽ за месяц',{exact:true}).fill(amount);await page.getByRole('textbox',{name:row.label+' — документ или основание',exact:true}).fill('УПД за месяц — проверка');await page.locator('#pnl-details-'+code).getByRole('checkbox').check()}
 await page.getByRole('textbox',{name:'Поиск статьи P&L',exact:true}).fill('неизвестная статья');await expect(page.getByText('Статьи не найдены',{exact:true})).toBeVisible();await page.getByRole('button',{name:'Сбросить фильтры',exact:true}).click();await expect(page.getByLabel('Выручка от продаж — ручная сумма, ₽ за месяц',{exact:true})).toHaveValue('1000,12');
 await page.getByLabel('Налоговый режим',{exact:true}).fill('Тестовый режим');await page.getByRole('combobox',{name:'Статус НДС',exact:true}).selectOption('not_payer');await page.getByRole('combobox',{name:'Доставка до МП и фулфилмент',exact:true}).selectOption('included_in_cogs');await page.getByRole('combobox',{name:'Учёт самовыкупов',exact:true}).selectOption('as_source');await page.getByRole('checkbox',{name:'Все расходы этого месяца внесены в журнал и проверены',exact:true}).check();
 await save(page);const report=await read(page,value);expect(report.totals.find(row=>row.key==='net_profit').amount).toBe('700.11');expect(report.settings.tax_rate).toBeNull();await overflow(page);
 await page.goto('/finance/pnl?month='+value);await expect(page.getByRole('heading',{name:'Отчёт за месяц'})).toBeVisible();const box=await page.getByRole('region',{name:'Финансовая таблица P&L'}).boundingBox();if(info.project.name==='desktop')expect(box.y).toBeLessThan(600);
 await page.screenshot({path:'artifacts/pnl-browser/report-'+info.project.name+'.png'});
});

test('closed month stays readable and its history loads on demand',async({page},info)=>{
 const value=month(info,4);await login(page,'/finance/pnl/readiness?month='+value);await fillViaApi(page,value);await page.reload();let historyRequests=0;page.on('request',r=>{if(r.url().endsWith('/history'))historyRequests++});await page.getByRole('button',{name:'Закрыть месяц',exact:true}).click();
 let dialog=page.getByRole('dialog');await dialog.getByLabel('Основание или причина').fill('Месяц проверен');await dialog.getByRole('button',{name:'Подтвердить закрытие'}).click();await expect(page.getByText('Месяц закрыт',{exact:true})).toBeVisible();expect(historyRequests).toBe(0);
 await section(page,'Заполнение');await expect(page.getByLabel('Выручка от продаж — ручная сумма, ₽ за месяц',{exact:true})).toBeDisabled();await page.getByRole('button',{name:'Выкладка: Выручка от продаж',exact:true}).click();await expect(page.getByRole('dialog').getByText('Документ из изолированной проверки',{exact:true})).toBeVisible();await page.keyboard.press('Escape');
 await section(page,'Закрытие месяца');await page.getByRole('button',{name:'Открыть корректировку',exact:true}).click();dialog=page.getByRole('dialog');await dialog.getByLabel('Основание или причина').fill('Получен уточняющий акт');await dialog.getByRole('button',{name:'Подтвердить корректировку'}).click();await expect(page.getByText('Черновик',{exact:true})).toBeVisible();await page.getByText(/История закрытия и корректировок/).click();await expect(page.getByText(/Версия .*Закрытие/)).toBeVisible();expect(historyRequests).toBeGreaterThan(0);await overflow(page);
});

test('missing field, validation and concurrent version preserve the draft',async({page},info)=>{
 const value=month(info,7);await login(page,'/finance/pnl/manual?month='+value+'#pnl-field-taxes');await page.getByRole('combobox',{name:'Статус статей',exact:true}).selectOption('all');await mode(page,'Начисленные налоги месяца','replace');await page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true}).fill('123.45');await page.getByRole('textbox',{name:'Начисленные налоги месяца — документ или основание',exact:true}).fill('');await page.getByRole('button',{name:'Сохранить и пересчитать',exact:true}).click();await expect(page.getByRole('alert').filter({hasText:'не менее трёх символов'})).toBeVisible();
 await fillViaApi(page,value);await page.getByLabel('Меню страницы',{exact:true}).click();await page.getByRole('button',{name:'Обновить данные',exact:true}).click();await expect(page.getByRole('button',{name:'Перечитать актуальную форму',exact:true})).toBeVisible();await expect(page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true})).toHaveValue('123.45');await expect(page.getByRole('button',{name:'Сохранить и пересчитать',exact:true})).toBeDisabled();await overflow(page);
});

test('month and page navigation protect dirty inline edits once',async({page},info)=>{
 const value=month(info,10);await login(page,'/finance/pnl/manual?month='+value);await page.getByRole('combobox',{name:'Статус статей',exact:true}).selectOption('all');await mode(page,'Начисленные налоги месяца','replace');await page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true}).fill('9.99');
 await page.getByRole('button',{name:/^Месяц:/}).click();await page.getByLabel('Месяц P&L',{exact:true}).fill('2025-12');let confirmations=0;page.once('dialog',dialog=>{confirmations++;return dialog.dismiss()});await page.getByRole('link',{name:'Открыть месяц',exact:true}).click();expect(confirmations).toBe(1);await expect(page).toHaveURL(new RegExp('month='+value));await expect(page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true})).toHaveValue('9.99');
 await page.getByRole('button',{name:/^Месяц:/}).click();page.once('dialog',dialog=>{confirmations++;return dialog.accept()});await section(page,'Источники');await expect(page.getByRole('heading',{name:'Источники',level:1})).toBeVisible();expect(confirmations).toBe(2);await overflow(page);
});

test('keyboard evidence and both densities keep their controls usable',async({page},info)=>{
 const value=month(info);await login(page,'/finance/pnl?month='+value);const errors=[];page.on('pageerror',e=>errors.push(e.message));const opener=page.getByRole('button',{name:'Выкладка: Выручка от продаж',exact:true});await opener.focus();await page.keyboard.press('Enter');const dialog=page.getByRole('dialog',{name:'Выкладка: Выручка от продаж',exact:true});await expect(dialog).toBeVisible();expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);await page.keyboard.press('Escape');await expect(opener).toBeFocused();await page.locator('[data-pnl-total="gross_profit"] button').click();await expect(page.getByRole('dialog',{name:'Выкладка: Валовая прибыль',exact:true})).toBeVisible();await page.keyboard.press('Escape');
 await page.getByLabel('Меню страницы',{exact:true}).click();const density=page.getByRole('button',{name:/Просторн/});await density.click();await page.keyboard.press('Escape');await overflow(page);await page.screenshot({path:'artifacts/pnl-browser/comfortable-'+info.project.name+'.png'});expect(errors).toEqual([]);
});

test('a failed source refresh leaves inline edits available for recovery',async({page},info)=>{
 const value=month(info,7);await login(page,'/finance/pnl/manual?month='+value);await page.getByRole('combobox',{name:'Статус статей',exact:true}).selectOption('all');await mode(page,'Начисленные налоги месяца','replace');await page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true}).fill('456.78');
 const pattern='**/api/pnl/'+value;await page.route(pattern,route=>route.request().method()==='GET'?route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({detail:'Источники временно недоступны'})}):route.continue());
 await page.getByLabel('Меню страницы',{exact:true}).click();await page.getByRole('button',{name:'Обновить данные',exact:true}).click();await expect(page.getByText('Источники временно недоступны',{exact:true})).toBeVisible({timeout:15000});await expect(page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true})).toHaveValue('456.78');
 await page.unroute(pattern);await page.getByRole('button',{name:'Повторить',exact:true}).click();await expect(page.getByText('Источники временно недоступны',{exact:true})).toHaveCount(0);await expect(page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true})).toHaveValue('456.78');await overflow(page);
});

 test('mobile visual viewport keeps saving above the screen keyboard',async({page},info)=>{
  test.skip(info.project.name!=='mobile','Screen keyboard is a mobile scenario');await login(page,'/finance/pnl/manual?month=2026-01');await page.getByRole('combobox',{name:'Статус статей',exact:true}).selectOption('all');
  // The save bar appears once there is something to save, as when typing with the keyboard open.
  await page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true}).fill('1');
  await page.evaluate(()=>{const viewport=window.visualViewport;Object.defineProperty(viewport,'height',{configurable:true,value:440});viewport.dispatchEvent(new Event('resize'))});
  const save=page.getByRole('region',{name:'Сохранение P&L'});await expect(save).toBeVisible();const box=await save.boundingBox();expect(box.y+box.height).toBeLessThanOrEqual(440);await overflow(page);
 });

test('custom catalog additions and included details preserve profit and monthly definitions',async({page},info)=>{
 test.setTimeout(120000);const value='2024-0'+(index(info)+1),suffix=info.project.name;
 await login(page,'/finance/pnl/manual?month='+value);let data=await fillViaApi(page,value);
 const base=await page.request.put('/api/pnl/'+value,{headers:{Origin:new URL(page.url()).origin},data:{version:data.version,source_hash:data.source_hash,settings:data.settings,lines:[{code:'company_opex',mode:'replace',amount:'100.00',source_note:'Основной итог офиса','verified':true}]}});expect(base.ok()).toBe(true);await page.reload();
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 async function createAttach(name,effect){
  await page.getByRole('button',{name:'Добавить статью',exact:true}).click();const dialog=page.getByRole('dialog',{name:'Собственные статьи P&L',exact:true});
  await dialog.getByRole('button',{name:'Создать статью в справочнике',exact:true}).click();await dialog.getByRole('textbox',{name:'Название статьи',exact:true}).fill(name);
  await dialog.getByRole('button',{name:'Создать в справочнике',exact:true}).click();await expect(dialog.getByRole('combobox',{name:'Статья из справочника',exact:true})).not.toHaveValue('');
  await dialog.getByRole('combobox',{name:'Как учитывать сумму',exact:true}).selectOption(effect);await dialog.getByRole('button',{name:'Добавить в черновик месяца',exact:true}).click();
  await expect(dialog).not.toBeVisible();await details(page,name);
 }
 const extra='Сертификация '+suffix,detail='Аренда '+suffix;
 await createAttach(extra,'additional');await page.getByLabel(extra+' — ручная сумма, ₽ за месяц',{exact:true}).fill('20,01');await page.getByRole('textbox',{name:extra+' — документ или основание',exact:true}).fill('Акт сертификации');await page.getByLabel('Сумма проверена и не включена в основной итог',{exact:true}).check();
 await save(page);data=await read(page,value);expect(data.totals.find(total=>total.key==='net_profit').amount).toBe('580.10');
 await createAttach(detail,'detail');await page.getByLabel(detail+' — ручная сумма, ₽ за месяц',{exact:true}).fill('40,15');await page.getByRole('textbox',{name:detail+' — документ или основание',exact:true}).fill('Договор аренды');await page.getByLabel('Сумма проверена и уже включена в основной итог',{exact:true}).check();
 await save(page);data=await read(page,value);expect(data.totals.find(total=>total.key==='net_profit').amount).toBe('580.10');expect(data.rows.find(row=>row.code==='company_opex').breakdown.remainder).toBe('59.85');
 await page.getByRole('combobox',{name:'Статус статей',exact:true}).selectOption('all');await page.locator('[data-pnl-total="net_profit"] button').click();const equation=page.getByRole('dialog',{name:'Выкладка: Чистая прибыль',exact:true});await expect(equation.getByRole('row').filter({hasText:extra})).toHaveCount(1);await expect(equation.getByRole('row').filter({hasText:detail})).toHaveCount(0);await page.keyboard.press('Escape');
 await page.getByRole('button',{name:'Добавить статью',exact:true}).click();const dialog=page.getByRole('dialog',{name:'Собственные статьи P&L',exact:true});await dialog.getByText(/Управление справочником/).click();await dialog.getByRole('button',{name:'Изменить: '+extra,exact:true}).click();await dialog.getByRole('textbox',{name:'Название статьи',exact:true}).fill(extra+' обновлена');await dialog.getByRole('checkbox',{name:'В архиве — недоступна для новых месяцев',exact:true}).check();await dialog.getByRole('button',{name:'Сохранить справочник',exact:true}).click();await expect(dialog.getByRole('button',{name:'Создать статью в справочнике',exact:true})).toBeVisible();await page.keyboard.press('Escape');
 await page.reload();await page.getByRole('combobox',{name:'Статус статей',exact:true}).selectOption('all');await expect(page.locator('[data-pnl-code]').filter({hasText:extra}).first()).toBeVisible();expect((await read(page,value)).rows.find(row=>row.custom?.name===extra).label).toBe(extra);await overflow(page);
 await page.screenshot({path:'artifacts/pnl-browser/custom-articles-'+suffix+'.png'});expect(errors).toEqual([]);
});
