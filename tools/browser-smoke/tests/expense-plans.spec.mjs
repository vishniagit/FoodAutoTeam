import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
const fields=[['commission_pct','commission','Комиссия'],['acquiring_pct','acquiring','Эквайринг'],['ads_pct','ads','Реклама площадки'],['logistics_per_unit','logistics','Логистика'],['storage_per_unit','storage','Хранение'],['other_per_unit','other','Прочее']];
const expense=(key,label,value)=>({key,label,amount:String(value*10),actual_amount:String((key==='commission'?280:value)*10),share:String(value/10),per_unit:String(value),actual_share:String((key==='commission'?280:value)/10),actual_per_unit:String(key==='commission'?280:value),planned:key==='commission'&&value===350});
function unit(mode,plan){const planned=mode==='plan'&&plan;return {since:'2026-10-01',until:'2026-10-23',mode,can_write:true,scenario:{mode,configured:plan?1:0,applied:planned?1:0,blocked:0},shared:[{provider:'wb',amount:'300',label:'Общие расходы WB'}],quality:[],note:'После расходов площадки и себестоимости; до собственных расходов бизнеса.',items:[{id:'synthetic-unit',code:'UNIT-TEST',name:'Синтетический набор из двух банок',provider:'wb',units:10,seller_price:'1000',payout:planned?'530':'600',cost:'100',profit:planned?'430':'500',margin:planned?43:50,includes_logistics:true,period_revenue:'10000',period_profit:planned?'4300':'5000',source_complete:true,ads_override_allowed:true,plan,scenario_state:planned?'plan':'fact',scenario_reason:null,expense_details:fields.map(([,key,label])=>expense(key,label,key==='commission'?(planned?350:280):key==='acquiring'?20:key==='ads'?100:0))}]}}
function structure(mode,plan){const planned=mode==='plan'&&plan,commission=planned?3500:2800;
 const def=(key,group,label,amount)=>({key,group,label,amount:String(amount),share:String(amount/100),per_unit:String(amount/10),previous_share:'0',source:planned?'Плановые условия':'Финансовый отчёт',complete:true});
 const rows=[def('commission','marketplace','Комиссия',commission),def('acquiring','marketplace','Эквайринг',200),def('storage','marketplace','Хранение',300),def('cogs','goods','Себестоимость',1000),def('ads_marketplace','promotion','Реклама площадок',1000),def('ledger_fulfillment','execution','Фулфилмент',200)];
 const t={revenue:'10000',units:10,profit_net:planned?'3800':'4500',profit_net_known:planned?'3800':'4500',profit_net_share:planned?'38':'45',profit_net_known_share:planned?'38':'45',cost_coverage:'100',ads_source:'marketplace'};
 const groups=[['marketplace','Площадки'],['goods','Товар'],['promotion','Продвижение'],['execution','Исполнение']].map(([key,label])=>({key,label}));
 const group_totals=[...groups,{key:'business',label:'Расходы бизнеса'}].map(g=>{const amount=rows.filter(r=>g.key==='business'?['promotion','execution'].includes(r.group):r.group===g.key).reduce((s,r)=>s+Number(r.amount),0);return {...g,amount:String(amount),share:String(amount/100),previous_share:'0',source:'Отчёт и план',complete:true}});
 return {since:'2026-10-01',until:'2026-10-23',partial:true,total:t,rows,groups,group_totals,quality:[],months:[],payroll_access:false,previous:{since:'2026-10-01',until:'2026-10-23',total:{...t,profit_net:'4500',profit_net_share:'45'}},scenario:{mode,configured:plan?1:0,applied:planned?1:0,blocked:0}};
}
async function fixtures(page,{readonly=false}={}){let plan=null;const writes=[];
 await page.route('**/api/v2/finance/unit-economics**',async route=>{const request=route.request(),url=new URL(request.url());if(request.method()==='PUT'){const body=request.postDataJSON();writes.push(body);plan={...body,id:'browser-plan',revision:1};return route.fulfill({json:plan})}const value=unit(url.searchParams.get('mode')||'fact',plan);value.can_write=!readonly;return route.fulfill({json:value})});
 await page.route('**/api/v2/finance/structure?**',route=>{const url=new URL(route.request().url());return route.fulfill({json:structure(url.searchParams.get('mode')||'fact',plan)})});
 return writes;
}
async function login(page){await page.goto('/login');const response=await page.request.post('/api/auth/demo',{headers:{Origin:new URL(page.url()).origin},data:{role:'head'}});expect(response.ok()).toBe(true);await page.goto('/finance/unit');await page.getByRole('link',{name:'Фактический отчёт',exact:true}).click()}
async function overflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true)}
async function openRates(page){const button=page.getByRole('button',{name:'Расходы и план',exact:true});if(page.viewportSize().width<600&&!await button.isVisible())await page.getByText('Подробнее',{exact:true}).click();await button.click()}
test('current and future expenses stay separate and follow the user into expense structure',async({page},info)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));const writes=await fixtures(page);await login(page);
 await expect(page.getByRole('button',{name:'Текущие условия',exact:true})).toHaveAttribute('aria-pressed','true');
 await openRates(page);const dialog=page.getByRole('dialog');
 await dialog.getByRole('textbox',{name:'Комиссия, %',exact:true}).fill('35');await dialog.getByLabel('Планируется с',{exact:true}).fill('2027-01-01');await dialog.getByRole('textbox',{name:'Основание плана',exact:true}).fill('Синтетический будущий тариф');
 await dialog.getByRole('button',{name:'Сохранить план',exact:true}).click();await expect(dialog.getByRole('status').filter({hasText:'План сохранён'})).toBeVisible();
 expect(writes).toHaveLength(1);expect(writes[0].overrides.commission_pct).toBe('35');expect(writes[0].overrides.acquiring_pct).toBeNull();expect(writes[0].effective_on).toBe('2027-01-01');
 await dialog.getByRole('button',{name:'Закрыть',exact:true}).click();await page.getByRole('button',{name:'Плановые расходы',exact:true}).click();
 await expect(page.getByRole('button',{name:'Плановые расходы',exact:true})).toHaveAttribute('aria-pressed','true');await expect(page.getByText(/Применено планов: 1 из 1/)).toBeVisible();
 await overflow(page);mkdirSync('artifacts/expense-plan-browser',{recursive:true});await page.screenshot({path:'artifacts/expense-plan-browser/'+info.project.name+'-unit.png',fullPage:true});
 await page.getByRole('link',{name:'Структура расходов',exact:true}).click();await expect(page.getByRole('heading',{name:/^Структура(?: расходов)?$/,level:1})).toBeVisible();
 expect(new URL(page.url()).searchParams.get('expenses')).toBe('plan');await expect(page.getByText(/Сравнение с текущими расходами за тот же период/)).toBeVisible();
 await page.getByLabel('Меню страницы',{exact:true}).click();await expect(page.getByRole('link',{name:'Скачать XLSX'})).toHaveAttribute('href',/mode=plan/);await page.keyboard.press('Escape');await overflow(page);
 await page.screenshot({path:'artifacts/expense-plan-browser/'+info.project.name+'-structure.png',fullPage:true});
 await page.getByLabel('Меню страницы',{exact:true}).click();await page.getByRole('link',{name:'Ставки по товарам',exact:true}).click();await page.getByRole('button',{name:'Текущие условия',exact:true}).click();
 await openRates(page);await expect(page.getByRole('dialog').getByRole('textbox',{name:'Комиссия, %',exact:true})).toHaveValue('35');
 expect(writes).toHaveLength(1);expect(errors).toEqual([]);
});
test('read-only finance can compare expenses without a save action',async({page})=>{
 const writes=await fixtures(page,{readonly:true});await login(page);await openRates(page);
 const dialog=page.getByRole('dialog');await expect(dialog.getByRole('textbox',{name:'Комиссия, %',exact:true})).toBeDisabled();await expect(dialog.getByRole('button',{name:'Сохранить план',exact:true})).toHaveCount(0);expect(writes).toHaveLength(0);
});
