// Q9 acceptance, only the isolated q9-stand.py fixture at 13182/13183.
const {chromium,expect}=require(process.env.PW);
const fs=require('node:fs');
const path=require('node:path');
const BASE='http://127.0.0.1:13182';
const OUT=process.env.OUT;
if(!OUT?.startsWith('/tmp/codex-Q9-'))throw Error('Owned Q9 output required');
fs.mkdirSync(OUT,{recursive:true});
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-dev-shm-usage']});
 const checks=[];
 try{
  const context=await browser.newContext({viewport:{width:1440,height:1000},locale:'ru-RU',serviceWorkers:'block'});
  const login=await context.request.post(BASE+'/api/auth/local/login',{headers:{origin:BASE},data:{login:'q9-head',password:'Q9-fixture-only'}});expect(login.ok()).toBeTruthy();
  const me=await (await context.request.get(BASE+'/api/v3/me')).json();
  await context.request.put(BASE+'/api/v3/me/prefs',{headers:{origin:BASE},data:{...me.prefs,onboarding:{dismissed:true},help_progress:Object.fromEntries(['shell','home','products','tasks','settings','finance','supply','tables','reports','sales','feedback','autopilot','new-products','team','insights','factory','editor'].map(s=>[s+'-v1','skipped']))}});
  const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{const u=new URL(route.request().url());return ['127.0.0.1','localhost'].includes(u.hostname)||['blob:','data:'].includes(u.protocol)?route.continue():route.abort();});
  async function goto(route){await page.goto(BASE+route);await expect(page.locator('main')).toBeVisible();await page.waitForTimeout(300);}
  async function select(label,value){await page.getByRole('combobox',{name:label,exact:true}).click();await page.getByRole('option',{name:value,exact:true}).click();}
  async function menu(label){await page.getByRole('button',{name:'Представления',exact:true}).click();await page.getByRole('menuitem',{name:label,exact:true}).click();}
  const suffix=Date.now().toString().slice(-6),viewName='Вид Q9 '+suffix,editedValue='Обновлено Q9 '+suffix;
  await goto('/products');await menu('Сохранить как…');await page.getByRole('textbox',{name:'Название',exact:true}).fill(viewName);await page.getByRole('checkbox',{name:'Команда',exact:true}).click();await page.getByRole('button',{name:'Сохранить изменения',exact:true}).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);await expect(page.getByRole('button',{name:'Представления',exact:true})).toContainText(viewName);
  const link=page.url();expect(link).toContain('?view=');checks.push('create-shared-view');
  const table=page.locator('[data-table-id="products.registry"]');
  await table.getByRole('textbox').fill('Товар');await expect(page.getByRole('button',{name:'Представления',exact:true})).toContainText('изменено');await menu('Сохранить изменения');await expect(page.getByRole('button',{name:'Представления',exact:true})).not.toContainText('изменено');checks.push('modified-and-save');
  await goto(link.replace(BASE,''));await expect(table.getByRole('textbox')).toHaveValue('Товар');checks.push('linked-view-restores-table-search');
  await page.screenshot({path:path.join(OUT,'products-shared.png')});
  await goto('/products?view=unavailable-q9');await expect(page.getByText('Представление недоступно',{exact:true})).toBeVisible();checks.push('unavailable-view-fallback');
  await goto('/settings?tab=fields');
  for(const [type,label] of Object.entries(process.env.SKIP_CREATE_FIELDS==='1'?{}:{text:'Текст',number:'Число',date:'Дата',select:'Список',url:'Ссылка',bool:'Да/нет'})){
    await page.getByRole('button',{name:'Создать поле',exact:true}).click();await page.getByRole('textbox',{name:'Название',exact:true}).fill(`Q9 ${type} ${suffix}`);await select('Тип',label);
    if(type==='select')await page.getByRole('textbox',{name:'Варианты списка — по одному на строку'}).fill('Первый\nВторой');
    const panel=page.locator('.side-panel').filter({has:page.getByRole('textbox',{name:'Название',exact:true})});
    await page.getByRole('textbox',{name:'Название',exact:true}).evaluate(el=>el.form.requestSubmit());
    await expect(page.getByRole('textbox',{name:'Название',exact:true})).toHaveCount(0);checks.push('create-field-'+type);
  }
  for(const label of ['Товары','Задачи','Поставщики','Расходы']){await page.getByRole('tab',{name:label,exact:true}).click();await expect(page.getByText('Проект Q9',{exact:true})).toBeVisible();checks.push('field-settings-'+label);}
  await page.getByRole('tab',{name:'Товары',exact:true}).click();
  await page.screenshot({path:path.join(OUT,'settings-fields.png')});
  await goto('/products/sku');const custom=page.getByRole('region',{name:'Свои поля',exact:true});await expect(custom).toBeVisible();await custom.locator('.q9-field-editor').filter({has:page.getByText('Проект Q9',{exact:true})}).getByRole('button').first().click();await custom.getByRole('textbox',{name:'Проект Q9',exact:true}).fill(editedValue);
  await page.route('**/api/v3/custom-fields/values/product/sku',async route=>{if(route.request().method()==='PUT'){await route.fulfill({status:409,json:{detail:'Конфликт Q9: значение изменилось'}});await page.unroute('**/api/v3/custom-fields/values/product/sku');}else await route.continue();});
  await custom.getByRole('textbox',{name:'Проект Q9',exact:true}).evaluate(el=>el.form.requestSubmit());await expect(custom.getByText('Конфликт Q9: значение изменилось')).toBeVisible();checks.push('value-conflict-keeps-draft');
  await custom.getByRole('textbox',{name:'Проект Q9',exact:true}).evaluate(el=>el.form.requestSubmit());await expect(custom.getByRole('button',{name:editedValue,exact:true})).toBeVisible();checks.push('value-save-versioned');
  await page.screenshot({path:path.join(OUT,'product-fields.png')});
  await goto('/products');await table.getByRole('button',{name:'Вид таблицы',exact:true}).click();await page.getByRole('dialog').getByRole('checkbox',{name:'Проект Q9',exact:true}).check();await page.keyboard.press('Escape');
  await expect(table.getByRole('columnheader',{name:/Проект Q9/})).toBeVisible();checks.push('custom-column-through-table-view');
  await table.getByRole('button',{name:'Ещё фильтры',exact:true}).click();await select('Поле','Проект Q9');await select('Условие','Равно');await page.getByRole('textbox',{name:'Значение',exact:true}).fill(editedValue);await page.getByRole('button',{name:'Готово',exact:true}).click();
  await expect(table.getByText(editedValue,{exact:true})).toBeVisible();await expect(table.getByText('Без продаж',{exact:true})).toHaveCount(0);checks.push('custom-filter-through-toolbar');
  await menu('Сохранить как…');await page.getByRole('textbox',{name:'Название',exact:true}).fill('Свои поля '+suffix);await page.getByRole('button',{name:'Сохранить изменения',exact:true}).click();await expect(page.getByRole('dialog')).toHaveCount(0);const customLink=page.url();await goto(customLink.replace(BASE,''));await expect(table.getByRole('columnheader',{name:/Проект Q9/})).toBeVisible();await expect(table.getByText(editedValue,{exact:true})).toBeVisible();await expect(table.getByText('Без продаж',{exact:true})).toHaveCount(0);checks.push('custom-column-and-filter-in-saved-view');

  await goto('/tasks?task=task');await expect(page.getByRole('region',{name:'Свои поля',exact:true})).toBeVisible();checks.push('task-inspector-fields');
  await goto('/finance?tab=expenses&expense=q9-expense');await expect(page.getByRole('region',{name:'Свои поля',exact:true})).toBeVisible();checks.push('expense-inspector-fields');
  await goto('/supply?tab=suppliers&selected=q9-supplier');await expect(page.getByRole('region',{name:'Свои поля',exact:true})).toBeVisible();checks.push('supplier-inspector-fields');
  await goto('/supply');await expect(page.getByRole('button',{name:'Представления',exact:true})).toBeVisible();checks.push('supply-views');
  const manager=await browser.newContext({viewport:{width:390,height:900},locale:'ru-RU',serviceWorkers:'block'});
  await manager.request.post(BASE+'/api/auth/local/login',{headers:{origin:BASE},data:{login:'q9-manager',password:'Q9-fixture-only'}});
  const managerMe=await (await manager.request.get(BASE+'/api/v3/me')).json();await manager.request.put(BASE+'/api/v3/me/prefs',{headers:{origin:BASE},data:{...managerMe.prefs,help_progress:Object.fromEntries(['shell','products','tasks','settings','finance','supply'].map(s=>[s+'-v1','skipped']))}});
  const mp=await manager.newPage();await mp.goto(link);await expect(mp.getByRole('button',{name:'Представления',exact:true})).toContainText(viewName);await mp.getByRole('button',{name:'Представления',exact:true}).click();await expect(mp.getByRole('menuitem',{name:'Поделиться с командой',exact:true})).toHaveCount(0);await expect(mp.getByRole('menuitem',{name:'Переименовать',exact:true})).toBeDisabled();checks.push('manager-shared-view-read-only');
  await mp.keyboard.press('Escape');await mp.goto(BASE+'/settings?tab=fields');await expect(mp.getByText('Настраивать поля могут руководитель и администратор.')).toBeVisible();await expect(mp.getByRole('button',{name:'Создать поле',exact:true})).toHaveCount(0);checks.push('manager-fields-read-only');
  expect(errors).toEqual([]);
 } finally {await browser.close();fs.writeFileSync(path.join(OUT,'flow.json'),JSON.stringify({checks},null,2));}
 console.log('Q9 acceptance checks:',checks.length);
})().catch(e=>{console.error(e);process.exitCode=1;});
