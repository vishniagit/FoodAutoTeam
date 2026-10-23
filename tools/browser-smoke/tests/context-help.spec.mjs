import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
const shots='../../artifacts/context-help-browser/screenshots';mkdirSync(shots,{recursive:true});
const financial={since:'2026-10-01',until:'2026-10-31',providers:[{provider:'wb',label:'WB',name:'WB',source:'проверяемый финансовый отчёт',complete:false,revenue:'1000.99',fees:'-200.49',payout:'800.50',lines:[],unknown:[]}],total:{revenue:'1000.99',fees:'-200.49',payout:'800.50',cogs:'300.09',profit:'500.41',profit_known:'500.41',complete:false,cost_coverage:'95',opex:'100.10',opex_count:1,profit_after_opex:'450.31',ads_adjustment:'50.00',ads_source:'bank',opex_accrual_since:'2026-10-01',opex_accrual_until:'2026-10-31'},products:[],gaps:[{key:'period',title:'Неполный отчёт WB',description:'Не все дни загружены'}],groups:[]};
async function login(page,compact=true,role='head',next='/finance'){
 await page.addInitScript(value=>localStorage.setItem('foodautoteam:workspace-view',JSON.stringify({compact:value})),compact);
 await page.route('**/api/v2/finance/overview?*',route=>route.fulfill({json:financial}));
 await page.goto('/login?next='+encodeURIComponent(next));await page.getByRole('combobox',{name:'Роль',exact:true}).selectOption(role);await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 if(role==='head')await expect(page.getByRole('heading',{name:'Финансы',exact:true})).toBeVisible();
}
async function fits(page,dialog){
 const box=await dialog.boundingBox(),viewport=page.viewportSize();expect(box.x).toBeGreaterThanOrEqual(7);expect(box.y).toBeGreaterThanOrEqual(7);expect(box.x+box.width).toBeLessThanOrEqual(viewport.width-7);expect(box.y+box.height).toBeLessThanOrEqual(viewport.height-7);
 expect(await dialog.evaluate(node=>getComputedStyle(node).position)).toBe('fixed');expect(await page.locator('a button,button a').count()).toBe(0);
}
for(const compact of [true,false])test('dialog fits the viewport and preserves kopecks at density '+compact,async({page},info)=>{
 const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));await login(page,compact);
 page.on('request',r=>{if(!['GET','HEAD'].includes(r.method()))writes.push(r.url())});
 await page.getByRole('button',{name:'Все показатели · 5'}).click();
 const trigger=page.getByRole('button',{name:'Пояснение: Валовая прибыль',exact:true}).first();await trigger.click();const dialog=page.getByRole('dialog',{name:'Валовая прибыль',exact:true});await expect(dialog).toBeVisible();
 await expect(dialog).toContainText('800,50');await expect(dialog).toContainText('300,09');await expect(dialog).toContainText('500,41');await expect(dialog).toContainText('2026-10-01');await expect(dialog).toContainText('не полностью');await fits(page,dialog);
 await expect(dialog.getByRole('link',{name:/Подробнее/})).toHaveAttribute('target','_blank');await page.screenshot({path:shots+'/'+info.project.name+'-'+(compact?'compact':'comfortable')+'.png'});
 await dialog.getByRole('button',{name:'Закрыть пояснение'}).click();await expect(dialog).toHaveCount(0);
 expect(errors).toEqual([]);expect(writes).toEqual([]);
});
test('keyboard focus, pin, escape and Shift+F1 follow the verified section',async({page})=>{
 await login(page);const trigger=page.getByRole('button',{name:'Пояснение: К выплате',exact:true}).first();await trigger.focus();const dialog=page.getByRole('dialog',{name:'К выплате',exact:true});await expect(dialog).toBeVisible();
 await trigger.press('Space');await page.mouse.move(0,0);await expect(dialog).toBeVisible();await expect(dialog.getByRole('link',{name:/Подробнее/})).toBeVisible();
 const popupPromise=page.waitForEvent('popup');await page.keyboard.press('Shift+F1');const popup=await popupPromise;await popup.waitForURL('**/team/knowledge?doc=guide-finance#kb-overview');await popup.close();await page.bringToFront();
 await page.keyboard.press('Escape');await expect(dialog).toHaveCount(0);
});
test('hover delay and portal crossing preserve the explanation',async({page},info)=>{
 test.skip(info.project.name!=='width-1440','Desktop pointer');await login(page);const article=page.locator('[data-ui=kpi-row] article').first();await article.hover();await page.waitForTimeout(300);await expect(page.getByRole('dialog')).toHaveCount(0);await expect(page.getByRole('dialog')).toBeVisible();await page.getByRole('dialog').hover();await page.waitForTimeout(200);await expect(page.getByRole('dialog')).toBeVisible();await page.mouse.move(0,0);await expect(page.getByRole('dialog')).toHaveCount(0);
});
test('restricted roles receive no finance metrics or contextual operands',async({page})=>{
 const reads=[];page.on('request',r=>{if(r.url().includes('/finance/overview'))reads.push(r.url())});await login(page,true,'viewer');await expect(page.getByRole('heading',{name:'Недостаточно прав доступа'})).toBeVisible();await expect(page.getByRole('button',{name:/Пояснение:.*прибыль/})).toHaveCount(0);expect(reads).toEqual([]);await expect(page.locator('body')).not.toContainText('800,50');
});
