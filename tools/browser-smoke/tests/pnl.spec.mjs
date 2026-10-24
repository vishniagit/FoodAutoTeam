import {test,expect} from '@playwright/test';
const month=info=>info.project.name==='desktop'?'2026-07':'2026-08';
async function login(page,route){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForURL('**/');await page.goto(route)}
async function overflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true)}
async function section(page,label){const select=page.getByRole('combobox',{name:'Раздел: P&L',exact:true});if(await select.isVisible())await select.selectOption({label});else await page.getByRole('navigation',{name:'Вкладки: P&L'}).getByRole('link',{name:label,exact:true}).click()}
async function read(page,value){const response=await page.request.get('/api/pnl/'+value);expect(response.ok()).toBe(true);return response.json()}
async function fillViaApi(page,value){
 const current=await read(page,value);
 const response=await page.request.put('/api/pnl/'+value,{headers:{Origin:new URL(page.url()).origin},data:{version:current.version,source_hash:current.source_hash,settings:{...current.settings,tax_regime:'Тестовый режим',vat_status:'not_payer',delivery_treatment:'included_in_cogs',self_buyouts:'as_source',business_expenses_confirmed:true},lines:current.rows.map(row=>({code:row.code,mode:'replace',amount:row.code==='sales'?'1000.12':row.code==='cogs'?'300.01':'0.00',source_note:'Документ из изолированной проверки',verified:true}))}});
 expect(response.ok()).toBe(true);return response.json();
}

test('automatic sources, missing totals and all four sections are readable',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await login(page,'/finance/pnl/auto?month=2026-09');
 await expect(page.getByRole('heading',{name:'Автоматическая форма',exact:true})).toBeVisible();
 const data=await read(page,'2026-09');expect(data.rows.find(row=>row.code==='taxes').amount).toBeNull();
 await section(page,'P&L');await expect(page.getByRole('heading',{name:'Отчёт за месяц'})).toBeVisible();await expect(page.getByLabel('Месяц P&L',{exact:true})).toHaveValue('2026-09');
 await expect(page.getByText('Нужны данные',{exact:true}).first()).toBeVisible();
 await section(page,'Полнота');await expect(page.getByRole('button',{name:'Закрыть месяц',exact:true})).toBeDisabled();
 await overflow(page);expect(errors).toEqual([]);
 await page.screenshot({path:'artifacts/pnl-browser/automatic-'+test.info().project.name+'.png',fullPage:true});
});

test('manual form saves documented kopecks and leaves tax rates unassumed',async({page},info)=>{
 test.setTimeout(90000);const value=month(info);await login(page,'/finance/pnl/manual?month='+value);
 await expect(page.getByRole('heading',{name:'Ручные суммы по статьям'})).toBeVisible();
 await expect(page.getByLabel('Налоговая ставка, % (если подтверждена)',{exact:true})).toHaveValue('');
 const data=await read(page,value);
 for(const row of data.rows){
  const details=page.locator('details').filter({has:page.getByRole('combobox',{name:row.label+' — способ заполнения',exact:true})});
  if(!await details.evaluate(element=>element.open))await details.locator('summary').click();
  await details.getByRole('button',{name:'Подтвердить ноль: '+row.label,exact:true}).click();
 }
 for(const [code,amount] of [['sales','1000,12'],['cogs','300,01']]){
  const row=data.rows.find(row=>row.code===code),input=page.getByLabel(row.label+' — ручная сумма, ₽ за месяц',{exact:true});
  await input.fill(amount);await page.getByRole('textbox',{name:row.label+' — документ или основание',exact:true}).fill('Акт за месяц — браузерная проверка');
  const details=page.locator('details').filter({has:input});await details.getByRole('checkbox',{name:'Сумма проверена по указанному источнику',exact:true}).check();
 }
 await page.getByLabel('Налоговый режим',{exact:true}).fill('Тестовый режим');
 await page.getByRole('combobox',{name:'Статус НДС',exact:true}).selectOption('not_payer');
 await page.getByRole('combobox',{name:'Доставка до МП и фулфилмент',exact:true}).selectOption('included_in_cogs');
 await page.getByRole('combobox',{name:'Учёт самовыкупов',exact:true}).selectOption('as_source');
 await page.getByRole('checkbox',{name:'Все расходы этого месяца внесены в журнал и проверены',exact:true}).check();
 const saved=page.waitForResponse(response=>response.url().endsWith('/api/pnl/'+value)&&response.request().method()==='PUT');
 await page.getByRole('button',{name:'Сохранить ручные данные',exact:true}).click();expect((await saved).status()).toBe(200);
 await expect(page.getByRole('status').filter({hasText:'Форма сохранена'})).toBeVisible();
 const report=await read(page,value);expect(report.totals.find(row=>row.key==='net_profit').amount).toBe('700.11');expect(report.settings.tax_rate).toBeNull();
 await page.reload();await expect(page.getByLabel('Выручка от продаж — ручная сумма, ₽ за месяц',{exact:true})).toHaveValue('1000.12');await overflow(page);
});

test('month close freezes a slice and reopening preserves its history',async({page},info)=>{
 const value=info.project.name==='desktop'?'2026-05':'2026-06';await login(page,'/finance/pnl/readiness?month='+value);await fillViaApi(page,value);await page.reload();
 await page.getByRole('button',{name:'Закрыть месяц',exact:true}).click();
 let dialog=page.getByRole('dialog');await dialog.getByLabel('Основание или причина').fill('Сверка по тестовым документам');await dialog.getByRole('button',{name:'Подтвердить закрытие'}).click();
 await expect(page.getByText('Месяц закрыт',{exact:true})).toBeVisible();
 await section(page,'Ручное заполнение');
 await expect(page.getByLabel('Выручка от продаж — ручная сумма, ₽ за месяц',{exact:true})).toBeDisabled();
 await section(page,'Полнота');
 await page.getByRole('button',{name:'Открыть корректировку',exact:true}).click();dialog=page.getByRole('dialog');await dialog.getByLabel('Основание или причина').fill('Получен уточняющий документ');await dialog.getByRole('button',{name:'Подтвердить корректировку'}).click();
 await expect(page.getByText('Черновик',{exact:true})).toBeVisible();
 const report=await read(page,value),history=await page.request.get('/api/pnl/'+value+'/history');expect(report.history_count).toBe(2);expect((await history.json()).items.map(row=>row.action)).toEqual(['reopen','close']);await overflow(page);
});

test('concurrent version preserves an unsaved manual amount until explicit reload',async({page},info)=>{
 const value=info.project.name==='desktop'?'2026-03':'2026-04';await login(page,'/finance/pnl/manual?month='+value);
 await page.getByRole('combobox',{name:'Начисленные налоги месяца — способ заполнения',exact:true}).selectOption('replace');
 await page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true}).fill('123.45');
 await fillViaApi(page,value);await page.getByRole('button',{name:'Проверить обновления источников',exact:true}).click();
 await expect(page.getByRole('button',{name:'Перечитать актуальную форму',exact:true})).toBeVisible();
 await expect(page.getByLabel('Начисленные налоги месяца — ручная сумма, ₽ за месяц',{exact:true})).toHaveValue('123.45');
 await expect(page.getByRole('button',{name:'Сохранить ручные данные',exact:true})).toBeDisabled();await overflow(page);
});

test('missing inputs explain their sources and link to the matching monthly field',async({page})=>{
 await login(page,'/finance/pnl?month=2026-09');
 const gaps=page.getByRole('region',{name:'Недостающие данные P&L'});await expect(gaps).toBeVisible();
 await page.getByRole('button',{name:'Выкладка: Выручка от продаж',exact:true}).click();
 let dialog=page.getByRole('dialog',{name:'Выкладка: Выручка от продаж',exact:true});
 await expect(dialog.getByRole('heading',{name:'Автоматический источник',exact:true})).toBeVisible();
 await expect(dialog.getByText(/Нет подключённых кабинетов/).first()).toBeVisible();
 await page.keyboard.press('Escape');
 await page.getByRole('button',{name:'Выкладка: Валовая прибыль',exact:true}).click();dialog=page.getByRole('dialog',{name:'Выкладка: Валовая прибыль',exact:true});
 await expect(dialog.getByRole('columnheader',{name:'Слагаемое',exact:true})).toBeVisible();
 await expect(dialog.getByText(/Нет сумм для предварительного подсчёта/)).toBeVisible();
 expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);await page.keyboard.press('Escape');
 await gaps.getByRole('link',{name:'Заполнить',exact:true}).first().click();
 await expect(page).toHaveURL(/\/finance\/pnl\/manual\?month=2026-09#pnl-field-sales/);
 await expect(page.getByRole('combobox',{name:'Выручка от продаж — способ заполнения',exact:true})).toBeInViewport();await overflow(page);
});

test('a documented manual total keeps its origin and missing automatic data visible',async({page},info)=>{
 const value=info.project.name==='desktop'?'2026-01':'2026-02';await login(page,'/finance/pnl?month='+value);await fillViaApi(page,value);await page.reload();
 await page.getByRole('button',{name:'Выкладка: Выручка от продаж',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'Выкладка: Выручка от продаж',exact:true});
 await expect(dialog.getByText('Документ из изолированной проверки',{exact:true})).toBeVisible();
 await expect(dialog.getByText(/Ручная сумма заменяет итог статьи/)).toBeVisible();
 await expect(dialog.getByText(/Нет подключённых кабинетов/)).toBeVisible();
 await expect(dialog.getByText(/Итог вручную 1.*000,12/)).toBeVisible();expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
 await page.screenshot({path:'artifacts/pnl-browser/evidence-'+info.project.name+'.png',fullPage:true});
});
