import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
const shots='../../artifacts/context-help-browser/screenshots';mkdirSync(shots,{recursive:true});
const financial={since:'2026-10-01',until:'2026-10-31',providers:[{provider:'wb',label:'WB',name:'WB',source:'проверяемый финансовый отчёт',complete:false,revenue:'1000.99',fees:'-200.49',payout:'800.50',lines:[],unknown:[]}],total:{revenue:'1000.99',fees:'-200.49',payout:'800.50',cogs:'300.09',profit:'500.41',profit_known:'500.41',complete:false,cost_coverage:'95',opex:'100.10',opex_count:1,profit_after_opex:'450.31',ads_adjustment:'50.00',ads_source:'bank',opex_accrual_since:'2026-10-01',opex_accrual_until:'2026-10-31'},products:[],gaps:[{key:'period',title:'Неполный отчёт WB',description:'Не все дни загружены'}],groups:[]};
async function login(page,compact=true,role='head',next='/finance'){
 await page.addInitScript(value=>localStorage.setItem('foodautoteam:workspace-view',JSON.stringify({compact:value})),compact);
 await page.route('**/api/v2/finance/overview?*',route=>route.fulfill({json:financial}));
 await page.goto('/login?next='+encodeURIComponent(next));await page.getByRole('combobox',{name:'Роль',exact:true}).selectOption(role);await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 if(role==='head'&&next==='/finance')await expect(page.getByRole('heading',{name:'Финансы',exact:true})).toBeVisible();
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

test('touch hold cancels on scrolling and preserves ordinary card navigation',async({page},info)=>{
 test.skip(info.project.name!=='width-390','Real touch at mobile width');await login(page,true,'head','/');
 const link=page.getByRole('link',{name:'Выручка за 30 закрытых дней',exact:true}),card=link.locator('xpath=ancestor::article');await card.scrollIntoViewIfNeeded();
 const client=await page.context().newCDPSession(page);
 async function point(){const box=await card.boundingBox();return {x:box.x+box.width/2,y:box.y+box.height/2}}
 let at=await point();await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[at]});await client.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:at.x,y:at.y-30}]});await page.waitForTimeout(650);await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await expect(page.getByRole('dialog')).toHaveCount(0);
 await card.scrollIntoViewIfNeeded();at=await point();await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[at]});await page.waitForTimeout(650);await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await expect(page.getByRole('dialog',{name:'Выручка за 30 закрытых дней',exact:true})).toBeVisible();await expect(page).toHaveURL('http://127.0.0.1:3971/');
 await page.keyboard.press('Escape');await link.tap();await expect(page).toHaveURL(/\/sales\?from=/);expect(await page.locator('a button,button a').count()).toBe(0);
});

test('custom advertising card facts show their own formula and source period',async({page},info)=>{
 test.skip(!['width-390','width-1440'].includes(info.project.name),'Fact cards at mobile and desktop widths');
 let reads=0;
 await page.route('**/api/v2/sales/ads',route=>{reads++;return route.fulfill({json:{since:'2026-10-01',until:'2026-10-07',enabled:true,updated_at:'2026-10-08T08:00:00Z',error:null,next_request_at:null,limitation:'Проверочная статистика',items:[{id:'fixture',name:'Проверочный товар',code:'FIXTURE',photo_url:null,nm_ids:['1'],spend:'100.00',spend_before:'0.00',views:1000,clicks:20,ctr:'2',cpc:'5.00',orders:2,cpo:'50.00',ads_revenue:'1000.00',revenue:'1200.00',drr:'8.33',campaigns:['1']}],campaigns:[],days:[{day:'2026-10-07',spend:'100.00',orders:2}],summary:{spend:'100.00',spend_before:'0.00',revenue:'1200.00',drr:'8.33',orders:2,campaigns:1}}})});
 await login(page,true,'head','/sales/ads');await page.getByRole('button',{name:'Пояснение: За заказ',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'За заказ',exact:true});await expect(dialog).toContainText(/100,00.*рекламы \/ 2 заказов = 50,00/);await expect(dialog).toContainText('50,00');await expect(dialog).toContainText('2026-10-01');await fits(page,dialog);expect(reads).toBe(1);
});
