import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const shots=fileURLToPath(new URL('../../../artifacts/context-help-browser/screenshots',import.meta.url));mkdirSync(shots,{recursive:true});
const financial={since:'2026-10-01',until:'2026-10-31',providers:[{provider:'wb',label:'WB',name:'WB',source:'проверяемый финансовый отчёт',complete:false,revenue:'1000.99',fees:'-200.49',payout:'800.50',lines:[],unknown:[]}],total:{revenue:'1000.99',fees:'-200.49',payout:'800.50',cogs:'300.09',profit:'500.41',profit_known:'500.41',complete:false,cost_coverage:'95',opex:'100.10',opex_count:1,profit_after_opex:'450.31',ads_adjustment:'50.00',ads_source:'bank',opex_accrual_since:'2026-10-01',opex_accrual_until:'2026-10-31'},products:[],gaps:[{key:'period',title:'Неполный отчёт WB',description:'Не все дни загружены'}],groups:[]};
async function login(page,compact=true,role='head',next='/finance'){
 await page.addInitScript(value=>localStorage.setItem('foodautoteam:workspace-view',JSON.stringify({compact:value})),compact);
 await page.route('**/api/v2/finance/overview?*',route=>route.fulfill({json:financial}));
 await page.goto('/login?next='+encodeURIComponent(next));await page.getByRole('combobox',{name:'Роль',exact:true}).selectOption(role);await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 if(role==='head'&&next==='/finance')await expect(page.getByRole('heading',{name:'Прибыль',exact:true})).toBeVisible();
 if(role==='head'&&next==='/finance')await page.getByRole('button',{name:/^Все показатели · /}).click();
}
async function explain(page,trigger){
 if(await trigger.isVisible()){await trigger.click();return}
 const anchor=trigger.locator('xpath=ancestor::*[@data-help-anchor][1]');await anchor.scrollIntoViewIfNeeded();const box=await anchor.boundingBox(),client=await page.context().newCDPSession(page),point={x:box.x+box.width/2,y:box.y+box.height/2};
 await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[point]});await page.waitForTimeout(650);await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await client.detach();
}
async function fits(page,dialog){
 const box=await dialog.boundingBox(),viewport=page.viewportSize();expect(box.x).toBeGreaterThanOrEqual(7);expect(box.y).toBeGreaterThanOrEqual(7);expect(box.x+box.width).toBeLessThanOrEqual(viewport.width-7);expect(box.y+box.height).toBeLessThanOrEqual(viewport.height-7);
 expect(await dialog.evaluate(node=>getComputedStyle(node).position)).toBe('fixed');expect(await page.locator('a button,button a').count()).toBe(0);
}
for(const compact of [true,false])test('dialog fits the viewport and preserves kopecks at density '+compact,async({page},info)=>{
 const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));await login(page,compact);
 page.on('request',r=>{if(!['GET','HEAD'].includes(r.method()))writes.push(r.url())});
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
 const link=page.getByRole('region',{name:'Показатели за 30 дней',exact:true}).getByRole('link',{name:'Выручка',exact:true}),card=link.locator('xpath=ancestor::article');await card.scrollIntoViewIfNeeded();
 const client=await page.context().newCDPSession(page);
 async function point(){const box=await card.boundingBox();return {x:box.x+box.width/2,y:box.y+box.height/2}}
 let at=await point();await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[at]});await client.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:at.x,y:at.y-30}]});await page.waitForTimeout(650);await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await expect(page.getByRole('dialog')).toHaveCount(0);
 await card.scrollIntoViewIfNeeded();at=await point();await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[at]});await page.waitForTimeout(650);await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await expect(page.getByRole('dialog',{name:'Выручка за 30 закрытых дней',exact:true})).toBeVisible();await expect(page).toHaveURL('http://127.0.0.1:3971/');
 await page.keyboard.press('Escape');await link.tap();await expect(page).toHaveURL(/\/sales\?from=/);expect(await page.locator('a button,button a').count()).toBe(0);
});

test('custom advertising card facts show their own formula and source period',async({page},info)=>{
 test.skip(!['width-390','width-1440'].includes(info.project.name),'Fact cards at mobile and desktop widths');
 let reads=0;
 await page.route('**/api/v2/sales/ads?*',route=>{reads++;return route.fulfill({json:{since:'2026-10-01',until:'2026-10-07',enabled:true,updated_at:'2026-10-08T08:00:00Z',error:null,next_request_at:null,limitation:'Проверочная статистика',items:[{id:'fixture',name:'Проверочный товар',code:'FIXTURE',photo_url:null,nm_ids:['1'],spend:'100.00',spend_before:'0.00',views:1000,clicks:20,ctr:'2',cpc:'5.00',orders:2,cpo:'50.00',ads_revenue:'1000.00',revenue:'1200.00',drr:'8.33',campaigns:['1']}],campaigns:[],days:[{day:'2026-10-07',spend:'100.00',orders:2}],summary:{spend:'100.00',spend_before:'0.00',revenue:'1200.00',drr:'8.33',orders:2,campaigns:1}}})});
 await login(page,true,'head','/sales/ads?provider=wb&from=2026-10-01&to=2026-10-07&period=7');await page.getByRole('group',{name:'Вид рекламы',exact:true}).getByRole('button',{name:'Карточки',exact:true}).click();await page.locator('[data-context-help="sales-ads.fact-8cfe1414"]').click();
 const dialog=page.getByRole('dialog',{name:'За заказ',exact:true});await expect(dialog).toContainText(/100,00.*рекламы \/ 2 заказов = 50,00/);await expect(dialog).toContainText('50,00');await expect(dialog).toContainText('2026-10-01');await fits(page,dialog);expect(reads).toBe(1);
});

const auditedProduct={id:'help-sku',code:'HELP',name:'Проверочный товар',category:'Еда',brand:'Демо',ean:'4601234567890',status:'active',version:1,is_bundle:false,photo_url:null,units:12,returns:1,revenue:'1234.56',stock:26,days_stock:'13',cost:'100.01',price:'200.00',margin:'25',stock_complete:false,sales_complete:false,unit_factor_confirmed:false,updated_at:'2026-10-23T10:00:00Z',channels:{wb:{sales_complete:false}},attention:[{key:'data',label:'Нужна проверка',detail:'Подтвердите упаковку',tone:'warning',count:1}]};
async function noNestedControls(page){expect(await page.locator('label button,button button,a button,button a').count()).toBe(0)}
for(const compact of [true,false])test('audited catalog tiles explain stock and exact revenue at density '+compact,async({page},info)=>{
 await page.route('**/api/v2/products?*',route=>route.fulfill({json:{items:[auditedProduct],total:1,since:'2026-10-01',until:'2026-10-20'}}));
 await login(page,compact,'head','/products?view=tiles');const card=page.locator('[data-ui="record-card"]').first();await expect(card).toBeVisible();expect(await card.locator('[data-context-help]').count()).toBeGreaterThanOrEqual(4);
 let writes=0;page.on('request',r=>{if(!['GET','HEAD'].includes(r.method()))writes++});
 await explain(page,card.locator('[data-context-help="product.tile-cover"]'));let dialog=page.getByRole('dialog',{name:'Запас в днях',exact:true});await expect(dialog).toContainText('меньше 14');await expect(dialog).toContainText('30 дней');await fits(page,dialog);await page.keyboard.press('Escape');
 const revenue=card.locator('[data-context-help="product.tile-revenue"]');if(await revenue.count()){await explain(page,revenue);dialog=page.getByRole('dialog',{name:'Выручка товара',exact:true});await expect(dialog).toContainText(/1\s234,56/)}else{await explain(page,card.locator('[data-context-help="product.tile-sales"]'));dialog=page.getByRole('dialog',{name:'Продажи товара',exact:true});await expect(dialog).toContainText('12')}await expect(dialog).toContainText('не полностью');await fits(page,dialog);await noNestedControls(page);expect(writes).toBe(0);
 await page.screenshot({path:shots+'/'+info.project.name+'-audited-tiles-'+compact+'.png'});
 await page.keyboard.press('Escape');const stockLink=card.locator('[data-coverage] a[aria-hidden=true]');await stockLink.evaluate(n=>n.scrollIntoView({block:'center'}));const stockBox=await stockLink.boundingBox();await stockLink.click({position:{x:8,y:Math.max(2,stockBox.height-8)}});await expect(page).toHaveURL(/\/products\/help-sku\?view=tiles/);
});
test('all procurement columns and mobile fields have usable help without changing inputs',async({page},info)=>{
 const row={sku_id:'help-sku',name:'Проверочный товар',code:'HELP',version:1,supplier_id:'supplier',unit_price:'10.09',production_days:5,delivery_days:3,moq:100,pack_units:12,shelf_life_days:180,safety_days:7,source_ref:'Договор для теста',effective_on:'2026-10-01'};
 await page.route('**/api/v2/supply/parameters',route=>route.fulfill({json:{today:'2026-10-23',can_write:true,items:[row],suppliers:[{id:'supplier',name:'Тестовый поставщик'}]}}));
 await page.route('**/api/v2/supply/parameters/suggestions',route=>route.fulfill({json:{items:[],note:'Нет предложений'}}));await page.route('**/api/v2/supply/parameters/stock-check',route=>route.fulfill({json:{items:[],summary:{mismatch:0,unknown:0},note:'Нет расхождений'}}));
 await login(page,true,'head','/supply/parameters');
 if(['width-320','width-390'].includes(info.project.name))await page.locator('[data-ui="record-card"]').first().getByText('Подробнее',{exact:true}).click();
 const trigger=page.locator('[data-context-help="procurement.moq"]').filter({visible:true}).last();await trigger.focus();const dialog=page.getByRole('dialog',{name:'MOQ — минимальная партия'});await expect(dialog).toBeVisible();await expect(dialog).toContainText('кратность');await fits(page,dialog);await page.keyboard.press('Escape');
 for(const id of ['unit-price','production-days','delivery-days','moq','pack-units','shelf-life','safety-days'])await expect(page.locator('[data-context-help="procurement.'+id+'"]').filter({visible:true}).first()).toBeVisible();
 await expect(page.getByRole('spinbutton',{name:'MOQ, шт. HELP',exact:true})).toHaveValue('100');await noNestedControls(page);expect(await page.locator('body').evaluate(n=>n.scrollWidth<=innerWidth)).toBe(true);
});
test('payout summary and signed difference preserve bank registration actions',async({page})=>{
 await page.route('**/api/v2/finance/payouts/register',route=>route.fulfill({json:{today:'2026-10-23',banks:['Тестовый банк'],can:{write:true},summary:{waiting:1,mismatch:0,expected_open:'700.09'},items:[{key:'wb-test',provider:'wb',channel:'WB',since:'2026-10-01',until:'2026-10-07',amount:'800.50',report_amount:'800.50',complete:false,without:['логистика'],received:'100.41',difference:'-700.09',state:'partial',state_name:'Частично',task:false,receipts:[{on:'2026-10-08',amount:'100.41',bank_account:'Тестовый банк',document:'Учебная платёжка'}]}]}}));
 await login(page,true,'head','/finance/payouts/register');await page.getByRole('button',{name:'Пояснение: Разница выплаты'}).click();const dialog=page.getByRole('dialog',{name:'Разница выплаты'});await expect(dialog).toContainText('100,41');await expect(dialog).toContainText('800,50');await expect(dialog).toContainText(/[−-]700,09/);await fits(page,dialog);await page.keyboard.press('Escape');await expect(page.getByRole('button',{name:'Пришли деньги',exact:true})).toBeVisible();for(const id of ['waiting','open','mismatch'])await expect(page.locator('[data-context-help="payout-register.'+id+'"]').first()).toBeVisible();await noNestedControls(page);
});
test('readiness explains restricted checks without treating inaccessible content as passed',async({page})=>{
 await page.route('**/api/v2/products/readiness',route=>route.fulfill({json:{limited_checks:['Документы'],ready:0,checks:[{key:'identity',label:'Данные',missing:1}],items:[{sku_id:'help-sku',name:'Проверочный товар',code:'HELP',content_ready:null,done:0,total:1,checks:[{key:'identity',ok:false,note:'Нужны данные',href:'/products/fill'}]}]}}));
 await login(page,true,'head','/products/readiness');await page.getByRole('button',{name:'Пояснение: Пройдены проверки'}).click();const dialog=page.getByRole('dialog',{name:'Пройдены проверки'});await expect(dialog).toContainText('Ограниченная роль');await expect(dialog).toContainText('Недоступны проверки: Документы');await fits(page,dialog);await noNestedControls(page);
});
