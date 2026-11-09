import {test,expect} from '@playwright/test';

const titles={orders:'Заказы',sales:'Реализация',finance:'Услуги',stocks:'Запас',prices:'Цены',quality:'Качество данных',funnel:'Ключевые показатели',payments:'Платежи',ads:'Продвижение',promos:'Акции',reviews:'Отзывы',questions:'Вопросы'};
function salesOverview(provider){
 const selected=provider==='all'?['wb','ozon','ym']:[provider],names={wb:'Wildberries',ozon:'Ozon',ym:'Яндекс Маркет'};
 const current={revenue:'8500',returns_amount:'500',net:'8000',units:10,returns:1,average:'850'},previous={revenue:'7000',returns_amount:'100',net:'6900',units:8,returns:1,average:'875'};
 const sum=t=>({...t,revenue:String(Number(t.revenue)*selected.length),returns_amount:String(Number(t.returns_amount)*selected.length),net:String(Number(t.net)*selected.length),units:t.units*selected.length,returns:t.returns*selected.length});
 return {since:'2026-10-01',until:'2026-10-24',previous:{since:'2026-09-07',until:'2026-09-30'},complete:false,previous_complete:true,
  total:{current:sum(current),previous:sum(previous)},providers:selected.map(p=>({provider:p,label:'Основной',name:names[p],complete:false,previous_complete:true,current,previous})),
  daily:[{day:'2026-10-01',...Object.fromEntries(selected.map(p=>[p,'4000']))},{day:'2026-10-24',...Object.fromEntries(selected.map(p=>[p,'4000']))}],
  products:[{id:'granola',code:'GR-1',name:'Гранола',photo_url:null,linked:true,revenue:String(8000*selected.length),previous_revenue:String(6900*selected.length),units:10*selected.length,returns:selected.length,channels:Object.fromEntries(selected.map(p=>[p,{revenue:'8000',units:10}]))}],updated_at:'2026-10-24T10:00:00Z'};
}
function analytics(kind){return {kind,title:titles[kind],since:'2026-10-01',until:'2026-10-24',complete:false,
 sources:[{account_id:'ym',account_label:'Магазины FBS и FBY',name:'Яндекс Маркет',provider:'ym',status:'partial',complete:false,reason:'NO_DATA: доступна только часть отчётов',updated_at:'2026-10-24T10:00:00Z',period:{since:'2026-10-01',until:'2026-10-24'},available_periods:[{since:'2026-10-02',until:'2026-10-02',status:'complete'}]}],
 metrics:[{key:'value',label:kind==='funnel'?'Показы товаров':'Подтверждённые данные',value:null,unit:'number'}],
 rows:[{id:null,provider:'ym',name:'Гранола — упаковка требует проверки',offer_id:'A',amount:kind==='finance'?'-5':null,status:'Требует проверки'}],columns:[{key:'name',label:'Товар'},{key:'amount',label:'Сумма',unit:'money'},{key:'status',label:'Состояние'}],
 series:kind==='stocks'||kind==='prices'?[]:[{date:'2026-10-01',complete:false,values:{units:null}},{date:'2026-10-02',complete:true,values:{units:0}}],lines:[{key:'units',label:'Единицы по данным источника',unit:'number'}],groups:[],weekly:[],history_started_at:null,scope_note:kind==='finance'?'Общие данные бизнес-кабинета; по магазинам не распределяются.':null,
 filters:{shops:kind==='orders'?[{id:11,name:'Магазин FBS',model:'FBS'}]:[],models:['orders','sales','stocks'].includes(kind)?['FBS','FBY']:[],warehouses:kind==='stocks'?['1','2']:[]}};}

test.beforeEach(async({page})=>{
 await page.route('**/api/marketplace-work/analytics?**',route=>route.fulfill({json:analytics(new URL(route.request().url()).searchParams.get('kind'))}));
 await page.route('**/api/v2/sales/overview?**',route=>route.fulfill({json:salesOverview(new URL(route.request().url()).searchParams.get('provider')||'all')}));
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForURL('**/');
});

test('shared marketplace selector, partial evidence and source table',async({page},info)=>{
 const errors=[],writes=[];page.on('pageerror',error=>errors.push(error.message));page.on('request',r=>{if(r.url().includes('/api/marketplace-work/')&&r.method()!=='GET')writes.push(r.url());});
 await page.goto('/sales?provider=ym&from=2026-10-01&to=2026-10-24');
 await expect(page.getByRole('heading',{level:1,name:'Продажи',exact:true})).toBeVisible();
 await expect(page.getByRole('combobox',{name:'Площадка',exact:true})).toHaveValue('ym');
 await page.getByText('Источники и подробности',{exact:true}).click();
 await expect(page.getByText(/Период не подтверждён полностью/)).toBeVisible();
 await expect(page.getByRole('cell',{name:/Гранола — упаковка требует проверки/})).toBeVisible();
 await page.getByText('Таблица значений графика').click();
 await expect(page.getByRole('cell',{name:'0',exact:true})).toBeVisible();
 await page.getByRole('combobox',{name:'Магазин',exact:true}).selectOption('11');
 await expect(page).toHaveURL(/campaign=11/);
 await page.getByRole('combobox',{name:'Площадка',exact:true}).selectOption('ozon');
 await expect(page).toHaveURL(/provider=ozon/);
 await expect(page).toHaveURL(/from=2026-10-01/);
 expect(new URL(page.url()).searchParams.has('campaign')).toBe(false);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 expect(writes).toEqual([]);expect(errors).toEqual([]);
 await page.screenshot({path:info.outputPath('shared-sales.png'),fullPage:true});
});

test('shared stock, prices, finance and weekly funnel remain honest on small screens',async({page},info)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 for(const [path,kind] of [['/supply/stock','stocks'],['/sales/prices','prices'],['/finance','finance'],['/sales/funnel','funnel'],['/sales/ads','ads'],['/sales/reviews','reviews']]){
  await page.goto(path+'?provider=ym&from=2026-10-01&to=2026-10-24');
  await expect(page.locator('[data-ui=marketplace-workspace]')).toBeVisible();
  const evidence=page.getByText('Источники и подробности',{exact:true});if(await evidence.count())await evidence.click();
  await expect(page.getByRole('heading',{level:2,name:titles[kind],exact:true})).toBeVisible();
  if(kind==='stocks'||kind==='prices')await expect(page.getByText(/с первого успешного снимка после обновления/)).toBeVisible();
  if(kind==='funnel'){
   await expect(page.getByText(/Дневные показатели и количества из процентов не восстанавливаются/)).toBeVisible();
   await expect(page.getByText('Открыли карточки',{exact:true})).toHaveCount(0);
  }
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:info.outputPath(kind+'.png'),fullPage:true});
 }
 expect(errors).toEqual([]);
});

test('Yandex uses the common sales layout, a single period and compatible page links',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.goto('/sales/yandex?from=2026-10-01&to=2026-10-24');
 await expect(page).toHaveURL(/\/sales\?.*provider=ym/);
 await expect(page.getByRole('heading',{level:1,name:'Продажи',exact:true})).toHaveCount(1);
 await expect(page.getByRole('button',{name:'Период: 2026-10-01 — 2026-10-24',exact:true})).toHaveCount(1);
 await expect(page.getByText('Исходные строки',{exact:false})).toHaveCount(0);
 await expect(page.getByRole('link',{name:'Прибыль',exact:true})).toHaveAttribute('href',/provider=ym/);
 await page.screenshot({path:info.outputPath('yandex-common-sales.png'),fullPage:true});
 for(const provider of ['wb','ozon','ym']){
  await page.getByRole('combobox',{name:'Площадка',exact:true}).selectOption(provider);
  await expect(page.getByRole('heading',{level:1,name:'Продажи',exact:true})).toHaveCount(1);
  await expect(page.getByRole('button',{name:'Период: 2026-10-01 — 2026-10-24',exact:true})).toHaveCount(1);
 }
 await page.goto('/sales/prices?provider=ym&from=2026-10-01&to=2026-10-24');
 await expect(page.getByRole('heading',{level:1,name:'Цены',exact:true})).toBeVisible();
 await expect(page.getByRole('group',{name:'Площадка',exact:true})).toHaveCount(0);
 const section=page.getByRole('region',{name:'Объект: Цены',exact:true}),picker=section.getByRole('button',{name:'Раздел: Цены',exact:true});if(await picker.isVisible())await picker.click();
 await expect(section.getByRole('navigation').getByRole('link',{name:'Акции',exact:true})).toHaveAttribute('href',/provider=ym/);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);expect(errors).toEqual([]);
});

test('a missing marketplace account has an empty state instead of zero charts',async({page})=>{
 await page.route('**/api/v2/sales/overview?**',route=>route.fulfill({json:{...salesOverview('ym'),providers:[],products:[]}}));
 await page.goto('/sales?provider=ym&from=2026-10-01&to=2026-10-24');
 await expect(page.getByRole('heading',{name:'Данные площадки ещё не загружены',exact:true})).toBeVisible();
 await expect(page.locator('[data-ui=kpi-row]')).toHaveCount(0);
 await expect(page.getByRole('link',{name:'Проверить подключения',exact:true})).toBeVisible();
});
