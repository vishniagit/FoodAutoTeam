import {test,expect} from '@playwright/test';

const url='/api/v2/settings/modules';
async function login(page,role='head'){
 const response=await page.request.post('/api/auth/demo',{data:{role},headers:{Origin:'http://127.0.0.1:3112'}});expect(response.ok()).toBeTruthy();
}
async function configure(page,hidden_modules){
 const settings=await (await page.request.get(url)).json();
 const response=await page.request.put(url,{data:{version:settings.version,hidden_modules},headers:{Origin:'http://127.0.0.1:3112'}});expect(response.ok()).toBeTruthy();
}
async function finance(page){await page.locator('summary').filter({hasText:/^Финансы/}).click();}
async function save(page){
 const response=page.waitForResponse(response=>response.url().endsWith('/v2/settings/modules')&&response.request().method()==='PUT');
 await page.getByRole('button',{name:'Сохранить',exact:true}).click();expect((await response).ok()).toBeTruthy();await expect(page.getByText('Настройки сохранены',{exact:true})).toBeVisible();
}

test('team modules persist, block direct and legacy links, and restore child choices',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await login(page);await configure(page,[]);await page.goto('/settings/modules');await finance(page);
 const parent=page.getByRole('switch',{name:'Раздел: Финансы',exact:true}),child=page.getByRole('switch',{name:'Модуль: Расчётный центр',exact:true});
 await child.uncheck();await parent.uncheck();await expect(child).toBeDisabled();await save(page);
 await page.reload();await finance(page);await expect(parent).not.toBeChecked();await expect(child).not.toBeChecked();
 await page.screenshot({path:testInfo.outputPath('modules-settings.png'),fullPage:true});
 await page.goto('/products/costs');await expect(page.getByRole('heading',{name:'Модуль скрыт',exact:true})).toBeVisible();
 await expect(page.getByRole('link',{name:'Настроить модули',exact:true})).toBeVisible();
 await page.goto('/legacy/lot-costs');await expect(page.getByRole('heading',{name:'Модуль скрыт',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Поиск Ctrl K'}).click();const dialog=page.getByRole('dialog',{name:'Поиск по рабочему пространству'});
 await dialog.getByRole('textbox').fill('Расчётный центр');await expect(dialog.getByRole('link',{name:'Расчётный центр',exact:true})).toHaveCount(0);await page.keyboard.press('Escape');
 await page.goto('/settings/modules');await finance(page);await parent.check();await save(page);await expect(child).not.toBeChecked();
 await page.goto('/finance/calculations/costs');await expect(page.getByRole('heading',{name:'Модуль скрыт',exact:true})).toBeVisible();
 await page.goto('/settings/modules');await finance(page);await child.check();await save(page);
 await page.goto('/finance/calculations');await expect(page.locator('[data-ui=hidden-module]')).toHaveCount(0);await expect(page.getByRole('heading',{name:'Расчётный центр',exact:true})).toBeVisible();
 await configure(page,['workspace:tasks','workspace:products']);await page.goto('/');
 const mobile=page.getByRole('navigation',{name:'Мобильная навигация'});await expect(mobile.getByRole('link',{name:'Товары',exact:true})).toHaveCount(0);await expect(mobile.getByRole('link',{name:'Мои задачи',exact:true})).toHaveCount(0);
 await page.screenshot({path:testInfo.outputPath('visible-home.png'),fullPage:true});await configure(page,[]);expect(errors).toEqual([]);
});

test('a colleague sees the same hidden module and cannot edit team settings',async({page})=>{
 await login(page);await configure(page,['workspace:products']);await login(page,'buyer');
 await page.goto('/products');await expect(page.getByRole('heading',{name:'Модуль скрыт',exact:true})).toBeVisible();await expect(page.getByRole('link',{name:'Настроить модули',exact:true})).toHaveCount(0);
 await page.goto('/settings/modules');await expect(page.getByText('Для этого раздела нужны дополнительные права',{exact:true})).toBeVisible();
 await login(page);await configure(page,[]);
});

test('filters inherited hiding, previews changes and keeps saving within reach',async({page},testInfo)=>{
 await login(page);await configure(page,['workspace:finance','page:/finance/calculations/costs','workspace:sales']);
 await page.goto('/settings/modules');await finance(page);
 await expect(page.getByRole('button',{name:'Сохранить',exact:true})).toBeInViewport();
 const bar=page.locator('[data-ui=module-savebar]');
 if(testInfo.project.name==='mobile'){
  const bounds=await bar.boundingBox(),mobile=await page.getByRole('navigation',{name:'Мобильная навигация'}).boundingBox();
  expect(bounds.y+bounds.height).toBeLessThanOrEqual(mobile.y);
 }
 await page.getByRole('button',{name:'Скрытые',exact:true}).click();await page.getByRole('textbox',{name:'Найти модуль'}).fill('Финансы себестоим');
 await expect(page.getByRole('switch',{name:'Модуль: Расчёт себестоимости',exact:true})).toBeDisabled();
 await page.getByRole('button',{name:'Открыть всё: Финансы',exact:true}).click();
 await expect(page.getByRole('switch',{name:'Раздел: Финансы',exact:true})).toHaveCount(0);
 await page.getByRole('button',{name:'Изменённые',exact:true}).click();
 await expect(page.getByRole('switch',{name:'Модуль: Расчёт себестоимости',exact:true})).toBeChecked();
 await page.screenshot({path:testInfo.outputPath('filtered-module-changes.png'),fullPage:true});await save(page);
 expect((await (await page.request.get(url)).json()).hidden_modules).toEqual(['workspace:sales']);await configure(page,[]);
});

test('hides catalog shortcuts and leaves notifications readable without hidden destinations',async({page},testInfo)=>{
 await login(page);await configure(page,['page:/settings/tools','workspace:tasks']);
 await page.route('**/api/notifications',route=>route.fulfill({json:[{id:'notice',kind:'task.created',object_ref:'task-a',title:'Проверить поставку',created_at:'2026-10-26T10:00:00Z'}]}));
 await page.goto('/settings/modules');await expect(page.getByRole('heading',{name:'Модули',exact:true})).toBeVisible();
 if(testInfo.project.name==='mobile'){
  await page.getByRole('button',{name:'Ещё',exact:true}).click();const menu=page.getByRole('dialog',{name:'Разделы',exact:true});
  await expect(menu.getByRole('link',{name:'Служебные инструменты',exact:true})).toHaveCount(0);await page.keyboard.press('Escape');
 }else await expect(page.locator('.fat-sidebar').getByRole('link',{name:'Служебные инструменты',exact:true})).toHaveCount(0);
 await page.getByRole('button',{name:'Уведомления',exact:true}).click();const feed=page.getByRole('dialog',{name:'Уведомления',exact:true});
 await expect(feed.getByRole('listitem').filter({hasText:'Проверить поставку'})).toBeVisible();await expect(feed.getByRole('link')).toHaveCount(0);
 await expect(feed.getByText('Модуль скрыт в настройках команды',{exact:true})).toBeVisible();await configure(page,[]);
});
