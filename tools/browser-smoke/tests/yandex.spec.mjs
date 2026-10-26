import {test,expect} from '@playwright/test';
const source={id:'ym',provider:'ym',label:'Яндекс Маркет · FBS и FBY',configured:true,streams:[
 {id:'ym-stocks',kind:'stocks',enabled:false,interval_minutes:60,version:1,last_success_at:null,error:null,supported:true,limitation:null},
 {id:'ym-reviews',kind:'reviews',enabled:false,interval_minutes:60,version:1,last_success_at:null,error:null,supported:false,limitation:'Контракт источника пока не подтверждён.'}]};
async function login(page){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForURL('**/')}
async function overflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true)}
test('third marketplace access, supported captures and unsupported streams',async({page})=>{
 await page.route('**/api/marketplace-work/sources',route=>route.fulfill({json:{accounts:[{id:'wb',provider:'wb',label:'WB',configured:true,streams:[]},{id:'ozon',provider:'ozon',label:'Ozon',configured:true,streams:[]},source],jobs:[]}}));
 await page.route('**/api/marketplace-work/yandex/check',route=>route.fulfill({json:{provider:'ym',read_only:true,campaigns:[{id:11,name:'Slim Team',model:'FBS'},{id:12,name:'Slim Team 2',model:'FBY'}]}}));
 await login(page);await page.goto('/tools/marketplace-sources');
 await expect(page.getByRole('heading',{name:source.label})).toBeVisible();
 await expect(page.getByRole('button',{name:'Загрузить остатки'})).toBeEnabled();
 await expect(page.getByRole('button',{name:'Загрузить отзывы'})).toBeDisabled();
 await page.getByRole('button',{name:'Проверить доступ Яндекс Маркета'}).click();
 await expect(page.getByRole('status').filter({hasText:'Slim Team · FBS, Slim Team 2 · FBY'})).toBeVisible();
 await overflow(page);
});
test('sales report selects Yandex and displays source absence without a zero report',async({page})=>{
 await page.route('**/api/marketplace-reports?**',route=>route.fulfill({json:{since:'2026-10-01',until:'2026-10-10',sources:[
  {provider:'wb',configured:true,report:null,next_retry_at:null},{provider:'ozon',configured:true,report:null,next_retry_at:null},
  {provider:'ym',configured:true,report:null,next_retry_at:null,error:'Яндекс Маркет не предоставил данные отчёта за этот период (NO_DATA). Прежние данные сохранены.'}]}}));
 await login(page);await page.goto('/sales/report?from=2026-10-01&to=2026-10-10&provider=ym');
 await expect(page.getByRole('button',{name:/Яндекс Маркет.*Нет отчёта/})).toHaveAttribute('aria-pressed','true');
 await expect(page.getByText(/NO_DATA/)).toBeVisible();
 await expect(page.getByRole('heading',{name:'Отчёта Яндекс Маркет за этот период нет'})).toBeVisible();
 await overflow(page);
});

test('Yandex overview shows real periods, incomplete reports and source anomalies',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const state={updated_at:'2026-10-24T09:00:00Z',enabled:true,error:null};
 await page.route('**/api/marketplace-work/yandex/overview',route=>route.fulfill({json:{connected:true,business_id:'9',account_id:'ym',shops:[{id:11,model:'FBS',name:'Slim Team'}],
  catalog:{...state,offers:2,mapped:1},orders:{...state,period:{since:'2026-09-25',until:'2026-10-24'},orders:3,ordered_units:4,cancelled_units:1},
  stocks:{...state,available:7,unknown_rows:1,reserve_conflicts:1},prices:{...state,priced:1,without_price:1},
  sales:{...state,period:{since:'2026-09-24',until:'2026-10-23'},complete:false,known_net_amount:'800',missing_reports:[{_model:'FBY',_report_month:'2026-10'}],error:'NO_DATA: получена часть отчёта'},
  finance:{...state,period:{since:'2026-09-24',until:'2026-10-23'},service_cost:'100',operations:3,settlement_verified:false},
  models:[{model:'FBS',orders:3,ordered_units:4,cancelled_units:1,available:7}],
  products:[{offer_id:'A',name:'Гранола',sku_id:null,available:null,price:null,ordered_units:4,unit_factor_confirmed:false}]}}));
 await login(page);await page.goto('/sales/yandex');
 await expect(page).toHaveURL(/\/sales\?.*provider=ym/);
 await expect(page.getByRole('heading',{level:1,name:'Продажи',exact:true})).toBeVisible();
 await page.getByText('Источники и подробности',{exact:true}).click();
 await expect(page.getByText(/резерв превышает годный запас/)).toBeVisible();
 await expect(page.getByText(/только полученная часть/)).toBeVisible();
 await expect(page.getByRole('cell',{name:'—',exact:true}).first()).toBeVisible();
 await expect(page.getByRole('link',{name:'Проверить сопоставление'})).toHaveAttribute('href','/tools/marketplace-offers');
 await overflow(page);expect(errors).toEqual([]);
});
