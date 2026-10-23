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
async function login(page,compact,partial=false,target){
 await page.addInitScript(value=>localStorage.setItem('foodautoteam:workspace-view',JSON.stringify({compact:value})),compact);
 await page.route('**/api/v2/finance/overview?*',route=>route.fulfill({json:overview(partial)}));
 await page.route('**/api/v2/finance/cash-ledger/policy',route=>route.fulfill({json:{version:0,ads_source:'unresolved',can_edit:true}}));
 await page.goto('/login?next='+encodeURIComponent(target??'/finance?from=2026-01-01&to='+(partial?'2026-01-21':'2026-01-31')));
 await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 if(target?.startsWith('/finance/structure'))await expect(page.getByRole('heading',{name:'Структура',exact:true})).toBeVisible();
 else await expect(page.getByRole('region',{name:'Общие расходы и прибыль'})).toBeVisible();
}
async function fits(page){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize().width);
 expect(await page.locator('a button,button a,label button,button button').count()).toBe(0);
 const dialog=page.getByRole('dialog');
 if(await dialog.count()){
  const box=await dialog.boundingBox(),viewport=page.viewportSize();
  expect(box.x).toBeGreaterThanOrEqual(7);expect(box.y).toBeGreaterThanOrEqual(7);
  expect(box.x+box.width).toBeLessThanOrEqual(viewport.width-7);expect(box.y+box.height).toBeLessThanOrEqual(viewport.height-7);
 }
}
// The driver's second scroll moves inline help below the fixed mobile bar.
// Verify the real hit target, then send an ordinary touch/mouse at that point.
async function clickVisible(locator){
 const point=await locator.evaluate(node=>{
  node.scrollIntoView({block:'center',behavior:'instant'});
  const boxes=Array.from(node.getClientRects());
  const box=boxes.find(box=>node.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2)))??node.getBoundingClientRect();
  const x=box.x+box.width/2,y=box.y+box.height/2;
  return {x,y,receivesPointer:node.contains(document.elementFromPoint(x,y))};
 });
 expect(point.receivesPointer).toBe(true);
 if(test.info().project.use.hasTouch)await locator.page().touchscreen.tap(point.x,point.y);
 else await locator.page().mouse.click(point.x,point.y);
}
for(const compact of [true,false])test('known profit, advertising choice and review navigation at density '+compact,async({page})=>{
 const errors=[],writes=[];page.on('pageerror',error=>errors.push(error.message));await login(page,compact);
 page.on('request',request=>{if(!['GET','HEAD'].includes(request.method()))writes.push(request.url())});
 const summary=page.getByRole('region',{name:'Общие расходы и прибыль'});
 await expect(summary).toContainText('379,89');await expect(summary).toContainText('Неполная: без 1 товаров');await expect(summary).toContainText('1,4 % выручки');
 await clickVisible(summary.getByRole('button',{name:'Пояснение: Прибыль после расходов',exact:true}));
 await expect(page.getByRole('dialog')).toContainText('известной части валовой прибыли');await expect(page.getByRole('dialog')).toContainText('379,89');await fits(page);await page.keyboard.press('Escape');
 await clickVisible(page.getByRole('button',{name:'Выбрать источник рекламы',exact:true}));
 await page.getByRole('combobox',{name:'Источник рекламных расходов',exact:true}).selectOption('bank');await fits(page);expect(writes).toEqual([]);
 await clickVisible(page.getByRole('link',{name:'На проверке',exact:true}));await expect(page.getByRole('heading',{name:'Операции на проверке',exact:true})).toBeVisible();
 await fits(page);expect(errors).toEqual([]);expect(writes).toEqual([]);
});
test('prorated expense stays an estimate and opens the full calendar month',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await login(page,true,true);
 const summary=page.getByRole('region',{name:'Общие расходы и прибыль'});await expect(summary).toContainText('13,77');await expect(summary).toContainText('оценка');
 await clickVisible(summary.getByRole('button',{name:'Пояснение: Расходы пропорционально дням',exact:true}));
 await expect(page.getByRole('dialog')).toContainText('не заменяет фактическую прибыль');await fits(page);await page.keyboard.press('Escape');
 await clickVisible(summary.getByRole('link',{name:'Показать полный месяц',exact:true}));await expect(page).toHaveURL(/to=2026-01-31/);await fits(page);expect(errors).toEqual([]);
});

function structure(){
 const specs=[['commission','marketplace','Комиссия',100],['logistics','marketplace','Логистика',50],['cogs','goods','Начисленная себестоимость',300],['ads_marketplace','promotion','Реклама площадок',20],['ledger_delivery','execution','До склада',20],['team_other','team','Команда и прочие операционные',150],['tax','tax','Налоги',50],['interest','financial','Проценты',10],['unclassified','unclassified','Не разнесено',0]];
 const labels={marketplace:'Площадки',goods:'Товар',promotion:'Продвижение',execution:'Исполнение',team:'Команда',tax:'Налоги',financial:'Финансовые',unclassified:'Не разнесено'};
 const rows=specs.map(([key,group,label,value])=>({key,group,label,amount:value.toFixed(2),share:String(value/10),per_unit:String(value/10),previous_share:String(value/10-1),source:group==='marketplace'?'отчёт WB, отчёт Ozon':'журнал',complete:true,providers:group==='marketplace'?[{provider:'wb',amount:value.toFixed(2),share:String(value/5),revenue:'500',per_unit:String(value/5),previous_share:String(value/5-2),complete:true,estimate:false}]:undefined}));
 const groups=Object.entries(labels).map(([key,label])=>({key,label})),group_totals=groups.map(g=>({...g,amount:String(rows.filter(r=>r.group===g.key).reduce((v,r)=>v+Number(r.amount),0)),share:String(rows.filter(r=>r.group===g.key).reduce((v,r)=>v+Number(r.share),0)),complete:true,source:'синтетические источники',previous_share:'10'}));
 group_totals.push({key:'business',label:'Расходы бизнеса',amount:'250',share:'25',complete:true,source:'журнал',previous_share:'24'});
 const total={revenue:'1000',units:10,profit_net:'300',profit_net_known:'300',profit_net_share:'30',profit_net_known_share:'30',cost_coverage:'100',ads_source:'marketplace'};
 const months=Array.from({length:6},(_,i)=>({since:`2025-${String(i+7).padStart(2,'0')}-01`,until:`2025-${String(i+7).padStart(2,'0')}-28`,rows,total,partial:i===5,quality:i===0?[{key:'access:wb',title:'Нет отчёта WB'}]:[]}));
 return {since:'2026-01-01',until:'2026-01-31',rows,total,groups,group_totals,partial:false,quality:[],months,payroll_access:false,previous:{since:'2025-12-01',until:'2025-12-31',total}};
}
for(const compact of [true,false])test('structure tables, monthly values and accessible charts at density '+compact,async({page})=>{
 const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));await page.route('**/api/v2/finance/structure?*',route=>route.fulfill({json:structure()}));
 await login(page,compact,false,'/finance/structure?from=2026-01-01&to=2026-01-31');page.on('request',r=>{if(!['GET','HEAD'].includes(r.method()))writes.push(r.url())});
 await expect(page.getByRole('region',{name:'Доли расходов и прибыли'})).toBeVisible();
 await clickVisible(page.getByRole('button',{name:'Пояснение: Площадкам',exact:true}).first());
 await expect(page.getByRole('dialog')).toContainText('150,00');await expect(page.getByRole('dialog').getByRole('link',{name:/Подробнее/})).toHaveAttribute('href',/#kb-structure$/);await page.keyboard.press('Escape');
 await expect(page.locator('body')).not.toContainText('Зарплата');await expect(page.locator('#structure-team')).toContainText('Команда и прочие операционные');
 await clickVisible(page.getByRole('button',{name:'WB',exact:true}));await expect(page.locator('#structure-marketplace')).toContainText('20 %');
 await expect(page.getByRole('link',{name:'Нет отчёта WB',exact:true}).first()).toBeVisible();
 await expect(page.getByRole('region',{name:'Расходы по месяцам'})).toContainText('неполный месяц');
 await fits(page);
 const details=page.getByRole('region',{name:'Водопад расходов'}).locator('details');await clickVisible(details.locator('summary'));await expect(details).toContainText('300,00');
 if(page.viewportSize().width<768)await clickVisible(page.getByRole('region',{name:'Водопад расходов'}).getByRole('button',{name:'Товар',exact:true}));
 else await clickVisible(page.locator('.recharts-bar-rectangle').nth(2));
 await expect(page.locator('#structure-goods')).toHaveJSProperty('open',true);
 await clickVisible(page.locator('#structure-goods>summary'));await expect(page.locator('#structure-goods')).toHaveJSProperty('open',false);
 if(page.viewportSize().width<768)await clickVisible(page.getByRole('region',{name:'Водопад расходов'}).getByRole('button',{name:'Товар',exact:true}));
 else await clickVisible(page.locator('.recharts-bar-rectangle').nth(2));
 await expect(page.locator('#structure-goods')).toHaveJSProperty('open',true);
 await expect(page.getByRole('link',{name:'Скачать XLSX',exact:true})).toHaveAttribute('href',/structure.xlsx.*months=6/);
 expect(errors).toEqual([]);expect(writes).toEqual([]);
});
