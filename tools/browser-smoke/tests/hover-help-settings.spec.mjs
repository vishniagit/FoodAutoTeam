import {test,expect} from '@playwright/test';

const finance={since:'2026-10-01',until:'2026-10-31',providers:[{provider:'wb',label:'WB',name:'WB',source:'проверочный финансовый отчёт',complete:false,revenue:'1000.99',fees:'-200.49',payout:'800.50',lines:[],unknown:[]}],total:{revenue:'1000.99',fees:'-200.49',payout:'800.50',cogs:'300.09',profit:'500.41',profit_known:'500.41',complete:false,cost_coverage:'95',opex:'100.10',opex_count:1,profit_after_opex:'450.31',ads_adjustment:'50.00',ads_source:'bank',opex_accrual_since:'2026-10-01',opex_accrual_until:'2026-10-31'},products:[],gaps:[],groups:[]};
async function login(page,next='/settings'){
 await page.route('**/api/v2/finance/overview?*',route=>route.fulfill({json:finance}));
 await page.goto('/login?next='+encodeURIComponent(next));
 await page.getByRole('combobox',{name:'Роль',exact:true}).selectOption('head');
 await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page).toHaveURL(new RegExp(next+'$'));
}
test('settings remembers hover off across navigation and reload while click help stays usable',async({page})=>{
 await login(page);
 const settings=page.getByRole('region',{name:'Настройки интерфейса'}),toggle=settings.getByRole('checkbox',{name:'Подсказки при наведении'});
 await expect(toggle).toBeChecked();await toggle.uncheck();await expect(toggle).not.toBeChecked();
 await expect(settings).toContainText('Ctrl + Alt + H');
 await page.goto('/finance');await expect(page.getByRole('heading',{name:'Прибыль',exact:true})).toBeVisible();
 const article=page.locator('[data-ui=kpi-row] article').first();await article.hover();await page.waitForTimeout(650);await expect(page.getByRole('dialog')).toHaveCount(0);
 await page.getByRole('button',{name:'Пояснение: К выплате',exact:true}).first().click();await expect(page.getByRole('dialog',{name:'К выплате',exact:true})).toBeVisible();await page.keyboard.press('Escape');
 await page.reload();await expect(page.getByRole('heading',{name:'Прибыль',exact:true})).toBeVisible();
 await article.hover();await page.waitForTimeout(650);await expect(page.getByRole('dialog')).toHaveCount(0);
 await page.getByRole('button',{name:'Меню страницы',exact:true}).click();
 const menuToggle=page.getByRole('checkbox',{name:'Подсказки при наведении'});await expect(menuToggle).not.toBeChecked();await menuToggle.check();await page.keyboard.press('Escape');
 await page.goto('/settings');await expect(toggle).toBeChecked();
 expect(await page.locator('a button,button a,label button').count()).toBe(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1)).toBe(false);
});
test('shortcut dismisses automatic help and keeps the menu setting synchronized',async({page},info)=>{
 test.skip(info.project.name!=='width-1440','Desktop hover and keyboard');
 await login(page,'/finance');const article=page.locator('[data-ui=kpi-row] article').first();
 await article.hover();await expect(page.getByRole('dialog')).toBeVisible();
 await page.keyboard.press('Control+Alt+h');await expect(page.getByRole('dialog')).toHaveCount(0);
 await expect(page.getByRole('status').filter({hasText:'Подсказки при наведении выключены'})).toBeVisible();
 await page.getByRole('button',{name:'Меню страницы',exact:true}).click();await expect(page.getByRole('checkbox',{name:'Подсказки при наведении'})).not.toBeChecked();await page.keyboard.press('Escape');
 await page.keyboard.press('Control+Alt+h');await page.mouse.move(0,0);await article.hover();await expect(page.getByRole('dialog')).toBeVisible();
});
test('interface preference remains available while system status cannot load',async({page})=>{
 await page.route('**/api/v2/settings/overview',route=>route.fulfill({status:503,json:{detail:'Проверочная недоступность источника'}}));
 await login(page);const toggle=page.getByRole('region',{name:'Настройки интерфейса'}).getByRole('checkbox',{name:'Подсказки при наведении'});
 await toggle.uncheck();await expect(toggle).not.toBeChecked();expect(await page.evaluate(()=>localStorage.getItem('foodautoteam:hover-help'))).toBe('off');
});
