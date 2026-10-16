import {test,expect} from '@playwright/test';
test('packaging Codex requests restore after reload and AI buttons use the shared accent styling',async({page})=>{
 test.setTimeout(60000);const errors=[];
 page.on('pageerror',error=>errors.push(error.message));
 const job={request_id:'browser-pending-request',status:'waiting_for_codex',projects:[]};
 await page.route('**/api/design/packaging-ai/status',route=>route.fulfill({json:{configured:false,codex_available:true}}));
 await page.route('**/api/design/packaging-ai/codex/requests?*',route=>route.fulfill({json:{items:[job]}}));
 await page.route('**/api/design/packaging-ai/codex/requests/browser-pending-request',route=>route.fulfill({json:job}));
 // Exercise the clipboard fallback used on HTTP LAN connections.
 await page.addInitScript(()=>Object.defineProperty(window,'isSecureContext',{value:false}));
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 await page.goto('/products/design');
 await page.getByRole('button',{name:/^Выбрать .+ · /}).first().click();
 await expect(page.getByText('Обработай заявку browser-pending-request',{exact:true})).toBeVisible();
 await expect(page).toHaveURL(/designSku=/);
 await page.reload();
 await expect(page.getByText('Обработай заявку browser-pending-request',{exact:true})).toBeVisible();
 const generate=page.getByRole('button',{name:'Создать заявку для Codex',exact:true});
 await expect(generate).toBeEnabled();
 expect(await generate.evaluate(element=>getComputedStyle(element).backgroundColor)).toBe(await generate.evaluate(element=>getComputedStyle(element).getPropertyValue('--ds-brand').trim()).then(value=>{const hex=value.replace('#','');return `rgb(${parseInt(hex.slice(0,2),16)}, ${parseInt(hex.slice(2,4),16)}, ${parseInt(hex.slice(4,6),16)})`;}));
 await page.getByRole('button',{name:'Скопировать команду для Codex',exact:true}).click();
 await expect(page.getByRole('button',{name:'Команда скопирована',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Проверить результат',exact:true}).click();
 await expect(page.getByRole('button',{name:'Проверить заявки',exact:true})).toBeEnabled();
 job.status='completed';job.projects=[{id:'browser-restored-design',title:'Готовый макет Codex',result_asset_id:'browser-restored-image',image_url:'/api/design/assets/browser-restored-image/image',version:1}];
 await page.route('**/api/design/assets/browser-restored-image/image',route=>route.fulfill({contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aL1sAAAAASUVORK5CYII=','base64')}));
 await page.getByRole('button',{name:'Проверить результат',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Готовый макет Codex',exact:true})).toBeVisible();
 await expect(page.getByText('Обработай заявку browser-pending-request',{exact:true})).toHaveCount(0);
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 expect(errors).toEqual([]);
});
test('packaging brief and iterative generation work from the product selection',async({page})=>{
 test.setTimeout(60000);
 const errors=[],runs=[];page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/api/design/packaging-ai/status',route=>route.fulfill({json:{configured:true}}));
 // Intercept the paid operation; product selection and brief preparation use the real API.
 await page.route('**/api/design/packaging-ai/generate',async route=>{
  runs.push(route.request().postDataJSON());
  await route.fulfill({json:{projects:[{id:'browser-design',title:'Тестовый вариант упаковки',
   result_asset_id:'browser-image',image_url:'/api/design/assets/browser-image/image',version:1,status:'draft'}],reused:false}});
 });
 await page.route('**/api/design/assets/browser-image/image',route=>route.fulfill({contentType:'image/png',
  body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aL1sAAAAASUVORK5CYII=','base64')}));
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 await page.goto('/products/design');
 await page.getByRole('button',{name:/^Выбрать .+ · /}).first().click();
 await page.getByRole('button',{name:/Плоская лицевая сторона/}).click();
 await page.getByLabel('Ширина макета, мм').fill('150');
 await page.getByLabel('Высота макета, мм').fill('240');
 await page.getByLabel('Для кого продукт').fill('Для семейного завтрака');
 await page.getByLabel('Цветовая палитра').fill('Белый и зелёный');
 await page.getByRole('button',{name:'Подготовить бриф',exact:true}).click();
 await expect(page.locator('details pre')).toContainText('Для семейного завтрака');
 await expect(page.locator('details pre')).toContainText('Белый и зелёный');
 await page.getByRole('button',{name:'Создать и сохранить вариант упаковки',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Тестовый вариант упаковки',exact:true})).toBeVisible();
 expect(runs[0].source_asset_ids).toEqual([]);
 expect(runs[0]).toMatchObject({deliverable:'artwork',width_mm:150,height_mm:240});
 const artwork=page.locator('article').filter({has:page.getByRole('heading',{name:'Тестовый вариант упаковки',exact:true})});
 await artwork.getByRole('button',{name:'Рассмотреть макет: Тестовый вариант упаковки',exact:true}).click();
 await expect(page.getByRole('dialog',{name:'Просмотр макета'})).toBeVisible();
 await page.getByRole('dialog').getByRole('button',{name:'Доработать этот вариант',exact:true}).click();
 await expect(page.getByLabel('Режим работы')).toHaveValue('refine');
 await expect(page.getByRole('button',{name:'Создать и сохранить вариант упаковки',exact:true})).toBeDisabled();
 await page.getByLabel('Пожелания к дизайну').fill('Увеличить название');
 await page.getByRole('button',{name:'Создать и сохранить вариант упаковки',exact:true}).click();
 await expect.poll(()=>runs.length).toBe(2);
 expect(runs[1]).toMatchObject({mode:'refine',source_asset_ids:['browser-image'],instructions:'Увеличить название'});
 expect(runs[1].request_id).not.toBe(runs[0].request_id);
 expect(errors).toEqual([]);
});
test('packaging design opens from the main navigation and the legacy workspace',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.goto('/login');
 await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 if(testInfo.project.name==='mobile'){
  await page.getByRole('button',{name:'Ещё',exact:true}).click();
  await page.getByRole('dialog').getByRole('link',{name:'Новые продукты',exact:true}).click();
 }else{
  await page.locator('.fat-sidebar').getByRole('link',{name:'Новые продукты',exact:true}).click();
 }
 await expect(page).toHaveURL(/\/products\/design$/);
 await expect(page.getByRole('heading',{name:'Рабочее место дизайнера упаковки',exact:true})).toBeVisible();
 await page.reload();
 await expect(page.getByRole('heading',{name:'Рабочее место дизайнера упаковки',exact:true})).toBeVisible();
 await page.goto('/legacy/new-products');
 await expect(page.getByRole('heading',{name:'Рабочее место дизайнера упаковки',exact:true})).toBeVisible();
 expect(errors).toEqual([]);
});
test('new workspace routes, search, task action and responsive product card',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.goto('/');
 await expect(page.getByRole('heading',{name:'FoodAutoTeam'})).toBeVisible();
 await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 await page.screenshot({path:testInfo.outputPath('my-day.png'),fullPage:true});
 await page.goto('/products');
 await expect(page.getByRole('heading',{name:'Товары',exact:true})).toBeVisible();
 await page.getByRole('link',{name:'Гранола с миндалём ST-001',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Гранола с миндалём',exact:true})).toBeVisible();
 await page.screenshot({path:testInfo.outputPath('product.png'),fullPage:true});
 const product=page.url();
 await page.getByRole('link',{name:'Данные',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Данные товара',exact:true})).toBeVisible();
 await page.goBack();await expect(page).toHaveURL(product);
 await page.reload();await expect(page.getByRole('heading',{name:'Гранола с миндалём',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Поиск Ctrl K',exact:true}).click();
 await page.getByRole('textbox',{name:'Товар, артикул, штрихкод или задача'}).fill('ST-001');
 await expect(page.getByRole('dialog').getByRole('link',{name:/Гранола с миндалём/})).toBeVisible();
 await page.keyboard.press('Escape');
 await page.goto('/tasks?create=1');
 await page.getByRole('textbox',{name:'Название',exact:true}).fill('Проверить новую поставку v2');
 await page.getByRole('dialog').getByRole('button',{name:'Создать',exact:true}).click();
 await expect(page.getByRole('link',{name:/Проверить новую поставку v2/})).toBeVisible();
 await page.getByRole('link',{name:/Проверить новую поставку v2/}).click();
 await page.getByRole('button',{name:'Взять в работу',exact:true}).click();
 await expect(page.getByText('В работе',{exact:true})).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 await page.goto('/settings/integrations');
 await expect(page.getByRole('heading',{name:'Интеграции',exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'1С',exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Битрикс24',exact:true})).toBeVisible();
 expect(errors).toEqual([]);
});

test('sales period stays stable and retained sections render without browser errors',async({page},testInfo)=>{
 test.setTimeout(90000);
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const salesRequests=[];
 page.on('request',request=>{if(new URL(request.url()).pathname==='/sales')salesRequests.push(request.url());});
 await page.goto('/login');
 await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 await page.goto('/sales?from=2026-10-04&to=2026-10-10');
 await expect(page.getByRole('heading',{name:'Продажи',exact:true})).toBeVisible();
 await page.waitForTimeout(1500);
 const settledUrl=page.url(),settledRequests=salesRequests.length;
 await page.waitForTimeout(1500);
 expect(page.url()).toBe(settledUrl);
 expect(salesRequests.length).toBe(settledRequests);
 await page.reload();
 await expect(page.getByRole('heading',{name:'Продажи',exact:true})).toBeVisible();
 for(const path of ['/sales/signals','/sales/prices','/sales/reviews','/supply/orders','/supply/stock','/supply/suppliers','/finance','/team','/team/processes','/settings/integrations','/settings/automation']){
  await page.goto(path);
  await expect(page.locator('#fat-main h1').first()).toBeVisible();
  await expect(page.locator('#fat-main .fat-error-state')).toHaveCount(0);
  await expect(page.getByText('Application error',{exact:false})).toHaveCount(0);
 }
 await page.goto('/');
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 await page.emulateMedia({colorScheme:'dark'});
 expect(await page.locator('.fat-shell').evaluate(element=>getComputedStyle(element).colorScheme)).toBe('light');
 await page.screenshot({path:testInfo.outputPath('repaired-my-day.png'),fullPage:true});
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 expect(errors).toEqual([]);
});

test('page display preferences and collapsible lists persist across reloads',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/api/v2/me/day',route=>route.fulfill({json:{
  approvals:[],decisions:[],signals:[],integrations:[],generated_at:'2026-10-13T09:00:00Z',
  kpis:[{label:'Тестовый показатель',value:'8',href:'/tasks'}],
  tasks:Array.from({length:8},(_,i)=>({id:`display-task-${i}`,title:`Задача для проверки ${i+1}`,due_at:'2026-10-15T09:00:00Z',status:'open',source:'manual'})),
 }}));
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 const tasks=page.locator('.fat-collapsible').filter({has:page.getByRole('button',{name:'Мои задачи 8',exact:true})});
 await expect(tasks.getByRole('listitem')).toHaveCount(5);
 await tasks.getByRole('button',{name:'Показать ещё 3',exact:true}).click();
 await expect(tasks.getByRole('listitem')).toHaveCount(8);
 await tasks.getByRole('button',{name:'Свернуть список',exact:true}).click();
 await expect(tasks.getByRole('listitem')).toHaveCount(5);
 await tasks.getByRole('button',{name:'Мои задачи 8',exact:true}).click();
 await expect(tasks.getByRole('button',{name:'Мои задачи 8',exact:true})).toHaveAttribute('aria-expanded','false');
 await page.locator('.fat-display-options>summary').click();
 await page.getByLabel('Показатели дня',{exact:true}).uncheck();
 await expect(page.locator('.fat-kpis')).toHaveCount(0);
 await page.reload();
 await expect(tasks.getByRole('button',{name:'Мои задачи 8',exact:true})).toHaveAttribute('aria-expanded','false');
 await expect(page.locator('.fat-kpis')).toHaveCount(0);
 await page.locator('.fat-display-options>summary').click();
 await expect(page.getByLabel('Показатели дня',{exact:true})).not.toBeChecked();
 await page.screenshot({path:testInfo.outputPath('display-options.png'),fullPage:true});
 await page.getByRole('button',{name:'Показать все блоки',exact:true}).click();
 await expect(page.locator('.fat-kpis')).toBeVisible();
 await page.keyboard.press('Escape');
 await expect(page.locator('.fat-display-options')).not.toHaveAttribute('open','');
 await tasks.getByRole('button',{name:'Мои задачи 8',exact:true}).click();
 await expect(tasks.getByRole('listitem')).toHaveCount(5);
 await page.goto('/settings');
 const streams=page.getByRole('button',{name:/^Загрузка данных с площадок /});
 await expect(streams).toBeVisible();await streams.click();
 await page.reload();await expect(streams).toHaveAttribute('aria-expanded','false');
 await streams.click();await expect(streams).toHaveAttribute('aria-expanded','true');
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 expect(errors).toEqual([]);
});

test('inner rule sections preserve edits and save the displayed parameters',async({page},testInfo)=>{
 const errors=[],saved=[];page.on('pageerror',error=>errors.push(error.message));
 let rule={code:'S1',name:'Товар заканчивается',role:'buyer',mode:'observe',version:1,config:{days:21,lead_days:2},last_result:{signals:5,created:2,closed:1}};
 await page.route('**/api/v2/automation/rules',route=>{
  if(route.request().method()==='PATCH'){
   const payload=route.request().postDataJSON();saved.push(payload);
   rule={...rule,...payload,version:rule.version+1};return route.fulfill({json:rule});
  }
  return route.fulfill({json:{items:[rule]}});
 });
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 await page.goto('/settings/automation');
 const conditions=page.getByRole('button',{name:'Пороги и условия 2',exact:true});
 await expect(conditions).toHaveAttribute('aria-expanded','true');
 await page.getByLabel('Порог запаса, дней',{exact:true}).fill('35');
 await expect(page.getByText('Изменения не сохранены',{exact:true})).toBeVisible();
 await conditions.click();await expect(page.getByLabel('Порог запаса, дней',{exact:true})).toBeHidden();
 await page.screenshot({path:testInfo.outputPath('inner-rule-collapsed.png'),fullPage:true});
 await conditions.click();await expect(page.getByLabel('Порог запаса, дней',{exact:true})).toHaveValue('35');
 await page.getByRole('button',{name:'Сохранить',exact:true}).click();
 await expect.poll(()=>saved.length).toBe(1);
 expect(saved[0]).toMatchObject({code:'S1',version:1,config:{days:35,lead_days:2},mode:'observe'});
 await expect(page.getByText('Изменения не сохранены',{exact:true})).toHaveCount(0);
 const result=page.getByRole('button',{name:'Последняя проверка',exact:true});
 await expect(result).toHaveAttribute('aria-expanded','false');await result.click();
 await expect(page.getByText('Создано задач',{exact:true})).toBeVisible();
 await conditions.click();await page.reload();
 await expect(conditions).toHaveAttribute('aria-expanded','false');
 await expect(result).toHaveAttribute('aria-expanded','true');
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 expect(errors).toEqual([]);
});

test('product search has a visible action and resets empty filters without losing the period',async({page})=>{
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 await page.goto('/products?status=archived&q=no-such-product&period=7&from=2026-10-01&to=2026-10-07');
 await expect(page.getByRole('heading',{name:'Нет товаров по выбранным условиям',exact:true})).toBeVisible();
 await expect(page.getByRole('link',{name:'Подключить источники',exact:true})).toHaveCount(0);
 await page.getByRole('button',{name:'Сбросить поиск и статус',exact:true}).click();
 await expect(page.getByRole('region',{name:'Карточки товаров',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Таблица',exact:true}).click();
 await expect(page.locator('.fat-table')).toBeVisible();
 const params=new URL(page.url()).searchParams;
 expect(params.has('q')).toBe(false);expect(params.has('status')).toBe(false);
 expect(params.get('from')).toBe('2026-10-01');expect(params.get('to')).toBe('2026-10-07');
 await page.getByLabel('Поиск по товару',{exact:true}).fill('Гранола');
 await page.getByRole('button',{name:'Найти товары',exact:true}).click();
 await expect(page).toHaveURL(/q=/);
 await expect(page.locator('.fat-table').getByRole('link',{name:'Гранола с миндалём ST-001',exact:true})).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('empty sources and purchase selection explain the next user action',async({page},testInfo)=>{
 await page.route('**/api/v2/settings/overview',route=>route.fulfill({json:{streams:[],rules:[],worker:null,owner:[]}}));
 await page.route('**/api/v2/supply/recommendations',route=>route.fulfill({json:{
  items:[{id:'ui-supply-sku',code:'UI-001',name:'Товар для проверки закупки',version:1,stock:10,days_stock:'3',quantity:20,reason:null,note:null,supplier_id:'ui-supplier',supplier_version:1,supplier_name:'Тестовый поставщик',lead_days:5,moq:1,pack_size:1}],
  suppliers:[{id:'ui-supplier',name:'Тестовый поставщик',version:1,moq:1,pack_size:1,lead_days:5}],
 }}));
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
 await page.goto('/settings');
 await expect(page.getByRole('heading',{name:'Подключения ещё не настроены',exact:true})).toBeVisible();
 await expect(page.getByRole('link',{name:'Настроить подключения',exact:true})).toBeVisible();
 await page.goto('/supply');
 await expect(page.getByRole('button',{name:'Сформировать заказы',exact:true})).toBeDisabled();
 await expect(page.getByText('Отметьте товары в карточках — после этого станет доступна кнопка «Сформировать заказы».',{exact:true})).toBeVisible();
 const choice=page.getByRole('checkbox',{name:'Выбрать Товар для проверки закупки',exact:true});await choice.check();
 await expect(page.getByRole('button',{name:'Сформировать заказы (1)',exact:true})).toBeEnabled();
 await page.getByRole('button',{name:'Снять выбор',exact:true}).click();await expect(choice).not.toBeChecked();
 await choice.check();await page.screenshot({path:testInfo.outputPath('purchase-next-action.png'),fullPage:true});
 await page.getByRole('button',{name:'Сформировать заказы (1)',exact:true}).click();
 await expect(page.getByRole('dialog',{name:'Заказы поставщикам',exact:true})).toBeVisible();
 await expect(page.getByLabel('Закупочная цена, ₽',{exact:true})).toBeVisible();
});

test('main menu tiles show live values and respect reduced motion',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 let products='6';
 await page.route('**/api/v2/me/day',route=>route.fulfill({json:{tasks:[],signals:[],decisions:[],approvals:[],integrations:[],generated_at:'2026-10-13T09:00:00Z',kpis:[{href:'/products',label:'Товаров в работе',value:products},{href:'/supply',label:'Заканчиваются',value:'2'},{href:'/sales',label:'Выручка за 30 дней',value:'142500',format:'money',complete:false}]}}));
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Главное меню',exact:true})).toBeVisible();
 const menu=page.getByRole('navigation',{name:'Разделы рабочего пространства',exact:true});
 await expect(menu.getByRole('link')).toHaveCount(8);
 const catalog=menu.getByRole('link',{name:'Открыть раздел: Товары',exact:true});
 await expect(catalog.locator('.fat-menu-value')).toHaveText('6');
 await expect(menu.getByRole('link',{name:'Открыть раздел: Продажи',exact:true})).toContainText('Данные неполные');
 products='8';await page.getByRole('button',{name:'Обновить главное меню',exact:true}).click();
 await expect(catalog.locator('.fat-menu-value')).toHaveText('8');
 await page.emulateMedia({reducedMotion:'reduce'});
 expect(await catalog.evaluate(element=>getComputedStyle(element).animationName)).toBe('none');
 expect(await catalog.locator('.fat-menu-value').evaluate(element=>getComputedStyle(element).animationName)).toBe('none');
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:testInfo.outputPath('main-menu-tiles.png'),fullPage:true});
 await catalog.click();await expect(page.getByRole('heading',{name:'Товары',exact:true})).toBeVisible();
 expect(errors).toEqual([]);
});
