import {test,expect} from '@playwright/test';
async function open(page){
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{level:1,name:/^Сегодня, /})).toBeVisible();
 await page.goto('/operations/autopilot');await expect(page.getByRole('heading',{name:'Автопилот',exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Весь ассортимент',exact:true})).toBeVisible();
}
test('assortment, observation and visible owner exception through real API',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await open(page);
 await expect(page.getByRole('heading',{name:'Весь ассортимент',exact:true})).toBeVisible();
 await expect(page.getByText('Кабинет не подключён',{exact:true}).first()).toBeVisible();
 await page.getByText('Правила и бюджеты',{exact:true}).click();
 await expect(page.getByRole('combobox',{name:'Режим',exact:true})).toHaveValue('observe');
 const saved=page.waitForResponse(response=>response.url().endsWith('/v2/autopilot/policies/price/wb')&&response.request().method()==='PUT');
 await page.getByRole('button',{name:'Сохранить правило',exact:true}).click();expect((await saved).status()).toBe(200);
 await page.getByRole('button',{name:'Проверить правила сейчас',exact:true}).click();
 await expect(page.getByRole('alert').filter({hasText:'владельца правила'})).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 await page.screenshot({path:info.outputPath('autopilot-observe.png'),fullPage:true});expect(errors).toEqual([]);
});
test('early automatic activation is rejected and new execution can be paused',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await open(page);
 if(await page.getByRole('button',{name:'Возобновить',exact:true}).count())await page.getByRole('button',{name:'Возобновить',exact:true}).click();
 await expect(page.getByRole('button',{name:'Остановить новые действия',exact:true})).toBeVisible();
 await page.getByText('Правила и бюджеты',{exact:true}).click();await page.getByRole('combobox',{name:'Режим',exact:true}).selectOption('auto');
 await page.getByRole('button',{name:'Сохранить правило',exact:true}).click();
 await expect(page.getByRole('alert').filter({hasText:'7 дней наблюдения'}).first()).toBeVisible();
 await expect(page.getByRole('combobox',{name:'Режим',exact:true})).toHaveValue('auto');
 await page.getByRole('button',{name:'Остановить новые действия',exact:true}).click();
 await expect(page.getByText('Новые действия остановлены',{exact:true})).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 await page.screenshot({path:info.outputPath('autopilot-paused.png'),fullPage:true});expect(errors).toEqual([]);
});
