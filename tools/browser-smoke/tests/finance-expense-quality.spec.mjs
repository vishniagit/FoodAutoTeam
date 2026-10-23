import {test,expect} from '@playwright/test';

// All values, operation counts and labels in these fixtures are invented.
function overview(partial=false){return {
 since:'2026-01-01',until:partial?'2026-01-21':'2026-01-31',
 providers:[{provider:'wb',label:'Тестовый кабинет',name:'WB',source:'продажи, сумма к перечислению',complete:true,
  revenue:'1000.99',fees:'-200.33',payout:'800.66',lines:[{key:'wb_estimate',label:'Удержания WB из продаж (комиссия, логистика и хранение вместе)',amount:'-200.33'}],unknown:[{key:'logistics',label:'Логистика'}]}],
 total:{revenue:'1000.99',fees:'-200.33',payout:'800.66',cogs:'300.11',profit:null,profit_known:'400.22',cost_coverage:'99',
  cost_missing_count:1,cost_missing_revenue_share:'1.4',complete:false,opex:'20.33',opex_count:2,ads_source:'unresolved',ads_adjustment:'0.00',
  profit_after_opex:null,profit_after_opex_known:partial?null:'379.89',opex_prorated:partial?'13.77':null,accrual_compatible_window:!partial},
 groups:[{key:'wb_estimate',label:'Удержания WB из продаж (комиссия, логистика и хранение вместе)'}],products:[],
 gaps:[{key:'ads_source',title:'Источник рекламы не выбран',description:'Нужно явное решение владельца'},
  {key:'unclassified',title:'Не разнесено 2 платежей на 12.34 ₽ — расходы могут быть занижены',description:'Синтетические платежи',href:'/finance/expenses?tab=review&from=2026-01-01&to=2026-01-31',action:'На проверке'}]
};}
async function login(page,compact,partial=false){
 await page.addInitScript(value=>localStorage.setItem('foodautoteam:workspace-view',JSON.stringify({compact:value})),compact);
 await page.route('**/api/v2/finance/overview?*',route=>route.fulfill({json:overview(partial)}));
 await page.route('**/api/v2/finance/cash-ledger/policy',route=>route.fulfill({json:{version:0,ads_source:'unresolved',can_edit:true}}));
 await page.goto('/login?next='+encodeURIComponent('/finance?from=2026-01-01&to='+(partial?'2026-01-21':'2026-01-31')));
 await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('region',{name:'Общие расходы и прибыль'})).toBeVisible();
}
async function fits(page){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
 expect(await page.locator('a button,button a,label button,button button').count()).toBe(0);
 const dialog=page.getByRole('dialog');
 if(await dialog.count()){
  const box=await dialog.boundingBox(),viewport=page.viewportSize();
  expect(box.x).toBeGreaterThanOrEqual(7);expect(box.y).toBeGreaterThanOrEqual(7);
  expect(box.x+box.width).toBeLessThanOrEqual(viewport.width-7);expect(box.y+box.height).toBeLessThanOrEqual(viewport.height-7);
 }
}
for(const compact of [true,false])test('known profit, advertising choice and review navigation at density '+compact,async({page})=>{
 const errors=[],writes=[];page.on('pageerror',error=>errors.push(error.message));await login(page,compact);
 page.on('request',request=>{if(!['GET','HEAD'].includes(request.method()))writes.push(request.url())});
 const summary=page.getByRole('region',{name:'Общие расходы и прибыль'});
 await expect(summary).toContainText('379,89');await expect(summary).toContainText('Неполная: без 1 товаров');await expect(summary).toContainText('1,4 % выручки');
 await summary.getByRole('button',{name:'Пояснение: Прибыль после расходов',exact:true}).click();
 await expect(page.getByRole('dialog')).toContainText('известной части валовой прибыли');await expect(page.getByRole('dialog')).toContainText('379,89');await fits(page);await page.keyboard.press('Escape');
 await page.getByRole('button',{name:'Выбрать источник рекламы',exact:true}).click();
 await page.getByLabel('Источник рекламных расходов',{exact:true}).selectOption('bank');await fits(page);expect(writes).toEqual([]);
 await page.getByRole('link',{name:'На проверке',exact:true}).click();await expect(page.getByRole('heading',{name:'Операции на проверке',exact:true})).toBeVisible();
 await fits(page);expect(errors).toEqual([]);expect(writes).toEqual([]);
});
test('prorated expense stays an estimate and opens the full calendar month',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await login(page,true,true);
 const summary=page.getByRole('region',{name:'Общие расходы и прибыль'});await expect(summary).toContainText('13,77');await expect(summary).toContainText('оценка');
 await summary.getByRole('button',{name:'Пояснение: Расходы пропорционально дням',exact:true}).click();
 await expect(page.getByRole('dialog')).toContainText('не заменяет фактическую прибыль');await fits(page);await page.keyboard.press('Escape');
 await summary.getByRole('link',{name:'Показать полный месяц',exact:true}).click();await expect(page).toHaveURL(/to=2026-01-31/);await fits(page);expect(errors).toEqual([]);
});
