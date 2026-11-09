import {test,expect} from '@playwright/test';
const finance={since:'2026-10-01',until:'2026-10-31',providers:[{provider:'wb',label:'WB',name:'WB',source:'проверочный финансовый отчёт',complete:false,revenue:'1000.99',fees:'-200.49',payout:'800.50',lines:[],unknown:[]}],total:{revenue:'1000.99',fees:'-200.49',payout:'800.50',cogs:'300.09',profit:'500.41',profit_known:'500.41',complete:false,cost_coverage:'95',opex:'100.10',opex_count:1,profit_after_opex:'450.31',ads_adjustment:'50.00',ads_source:'bank',opex_accrual_since:'2026-10-01',opex_accrual_until:'2026-10-31'},products:[],gaps:[],groups:[]};
async function login(page,next='/settings'){
 await page.route('**/api/v2/finance/overview?*',route=>route.fulfill({json:finance}));await page.goto('/login?next='+encodeURIComponent(next));await page.getByRole('combobox',{name:'Роль',exact:true}).selectOption('head');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await expect(page).toHaveURL(new RegExp(next+'$'));
}
test('settings explains click-only help and no longer offers hover or shortcut controls',async({page})=>{
 await page.addInitScript(()=>localStorage.setItem('foodautoteam:hover-help','on'));await login(page);
 await expect(page.getByRole('checkbox',{name:'Подсказки при наведении'})).toHaveCount(0);await page.getByRole('button',{name:'Меню страницы',exact:true}).click();await expect(page.locator('[data-page-popover]')).toContainText('Пояснения открываются по кнопке ⓘ');await expect(page.locator('[data-page-popover]')).not.toContainText('Ctrl + Alt + H');await page.keyboard.press('Escape');
 await page.goto('/finance');const article=page.locator('[data-ui=kpi-row] article').first();await article.hover();await page.waitForTimeout(800);await expect(page.getByRole('dialog')).toHaveCount(0);
 await page.getByRole('button',{name:/^Все показатели · /}).click();const trigger=page.getByRole('button',{name:'Пояснение: К выплате',exact:true}).first();await trigger.click();await expect(page.getByRole('dialog',{name:'К выплате',exact:true})).toBeVisible();await page.keyboard.press('Escape');await expect(trigger).toBeFocused();
 await page.reload();await article.hover();await page.waitForTimeout(800);await expect(page.getByRole('dialog')).toHaveCount(0);
 await page.getByRole('button',{name:'Меню страницы',exact:true}).click();await expect(page.getByRole('checkbox',{name:'Подсказки при наведении'})).toHaveCount(0);await expect(page.locator('[data-page-popover]')).toContainText('Пояснения открываются по кнопке ⓘ');await page.keyboard.press('Escape');
 expect(await page.locator('a button,button a,label button').count()).toBe(0);expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1)).toBe(false);
});
test('retired shortcut cannot re-enable passive help or dismiss deliberate help',async({page},info)=>{
 test.skip(info.project.name!=='width-1440','Desktop hover and keyboard');await login(page,'/finance');const article=page.locator('[data-ui=kpi-row] article').first();
 await page.keyboard.press('Control+Alt+h');await article.hover();await page.waitForTimeout(800);await expect(page.getByRole('dialog')).toHaveCount(0);
 await article.locator('[data-context-help]').click();await page.keyboard.press('Control+Alt+h');await expect(page.getByRole('dialog')).toBeVisible();await page.keyboard.press('Escape');
});
test('help interaction instructions remain available when system status cannot load',async({page})=>{
 await page.route('**/api/v2/settings/overview',route=>route.fulfill({status:503,json:{detail:'Проверочная недоступность источника'}}));await login(page);await page.getByRole('button',{name:'Меню страницы',exact:true}).click();await expect(page.locator('[data-page-popover]')).toContainText('Пояснения открываются по кнопке ⓘ');
});
