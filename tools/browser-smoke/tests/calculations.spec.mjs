import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const shots=path.join(root,'artifacts/ui-shots/calculations-preview-20261022');mkdirSync(shots,{recursive:true});
const day='2026-10-22',sku='calculation-fixture-product';
async function activate(page,target){if(page.viewportSize().width<=600)await target.tap();else await target.click()}
const product={id:sku,code:'1201008119',name:'Апельсиновые батончики в шоколаде, 6 штук',category:'Батончики',status:'active',cost_version:1,cost:null,planned_cost:'280.09',unit:'набор 6 шт.',source_ref:null,legacy_cost:null,channels:['WB','Ozon']};
const cost={id:'cost-1',version:1,effective_on:day,state:'planned',unit:'Единица продажи SKU 1201008119',unit_cost:'280.091438',source_ref:'Сценарий из документов команды, дата и состав требуют сверки',source_row_id:null,snapshot:{dependencies:[]},created_at:day+'T08:00:00Z',lines:[{label:'Закупка набора батончиков Апельсиновое желе в шоколаде, 6 штук',kind:'product',quantity:'1',unit_price:'246',unit:'Единица продажи SKU 1201008119',source_ref:'Счёт производителя и подтверждение состава упаковки',amount:'246'},{label:'Короб, плёнка, этикетка',kind:'packaging',quantity:'1',unit_price:'34.091438',unit:'комплект',source_ref:'Расчёт упаковки',amount:'34.091438'}]};
async function fixtures(page){
 let resolved=false,costs=[cost],records=[],budgets=[];
 await page.route('**/api/calculation-center**',async route=>{
  const url=new URL(route.request().url()),p=url.pathname.replace('/api/calculation-center',''),method=route.request().method(),body=method==='POST'?route.request().postDataJSON():null;
  let response;
  if(!p)response={as_of:day,total:1,missing:1,can_write:true,items:[product]};
  else if(p==='/imports'&&method==='GET')response={items:['Бюджет и производители','Юнит-экономика','Дегустации','План команды','Витрина WB','Витрина Ozon','Ассортиментный портфель'].map((name,i)=>({id:'batch-'+i,name,source_ref:'Документ команды',metadata:{rows:[5984,1128,123,296,363,424,889][i],kinds:{cost:77}},created_at:day+'T08:00:00Z'}))};
  else if(p==='/cost-candidates')response={items:[{...product,candidates:[{id:'source-row',version:1,status:'review',sheet:'Юнит WB / Ozon',source_line:19,cost:'281',unit:null,name:product.name,code:product.code,issues:[],source_ref:'Синтетический документ',document:'Расчёт команды',source_group:'batch-1:unit'}],storefronts:[]}],unmatched:[]};
  else if(p==='/rows')response={total:1,offset:0,limit:15,issues_summary:[],items:[{id:'source-row',import_id:'batch-1',kind:'cost',sheet:'Юнит WB / Ozon',source_line:19,payload:{name:product.name,code:product.code,cost:'281',raw:{B:product.code,O:'281'},suggestions:[]},issues:['Подтвердить число упаковок и дату стоимости'],sku_id:sku,status:resolved?'linked':'review',version:resolved?2:1,resolution:{}}]};
  else if(p.endsWith('/comparison'))response={source_version:1,source:{name:product.name,code:product.code,ingredients:null,weight:null,barcodes:[]},catalog:{name:product.name,code:product.code,ingredients:'Синтетические ингредиенты',weight:'180',barcodes:['460000000001']}};
  else if(p.endsWith('/resolve')){resolved=true;response={id:'source-row',version:2,status:'linked'}}
  else if(p.endsWith('/costs')&&method==='GET')response={items:costs};
  else if(p.endsWith('/costs')&&method==='POST'){const next={...cost,...body,id:'cost-2',version:2,unit_cost:'280.090000',snapshot:{dependencies:[]},lines:body.lines.map(line=>({...line,amount:line.unit_price}))};costs=[next,...costs];response=next}
  else if(p.endsWith('/forecast/preview'))response={preview_hash:'d'.repeat(64),inputs:body,result:{state:'ready',reliable:true,daily:'5.000000',forecast_30d:'150',observed_days:20,recorded_oos_days:0,xyz:'X',variation:'0',algorithm:'weighted56-v1',backtest:{samples:6,mae:'0'},daily_forecast:Array.from({length:30},(_,i)=>({day:'2026-11-'+String(i+1).padStart(2,'0'),units:'5'}))}};
  else if(p.endsWith('/preview')&&p!=='/budget/preview'){
   const kind=body.kind,result=kind==='economics'?{state:'ready',profit:'249.91',margin_pct:'24.99',minimum_price:'777.99',break_even_price:'583.49',period_after_overhead:'23990.86',breakdown:[{label:'Цена продавца',amount:'1000'},{label:'Себестоимость',amount:'280.09'},{label:'Удержания',amount:'300'},{label:'Реклама',amount:'100'},{label:'Логистика площадки',amount:'50'},{label:'Фулфилмент',amount:'20'}]}:kind==='procurement'?{state:'ready',reasons:[],quantity:60,budget_required:'16805.49',eligible_inbound:0,demand:'70',days_of_stock:'2',days_without_stock_risk:[{day:'2026-11-05',missing_units:'60'}]}:{state:'ready',reasons:[],investment:'29309.14',purchase:'28009.14',monthly_contribution:'5000',payback_months:'5.86',sell_through_months:'2',tasting:{sensory:{score_pct:'80',count:1}}};
   response={kind,inputs:body.inputs,preview_hash:'a'.repeat(64),cost_is_plan:true,cost,result};
  }else if(p==='/budget/preview')response={inputs:body,preview_hash:'b'.repeat(64),actual_opex:{count:2,total:'50'},result:{opening_cash:'100',inflow:'0',outflow:'300',closing_cash:'-200',funding_gap:'200',minimum_cash:'-200',daily:body.lines.map(row=>({...row,balance:'-200'}))}};
  else if(p==='/budget/records'&&method==='GET')response={items:budgets};
  else if(p==='/budget/records'){response={id:'budget-1'};budgets.push({id:'budget-1',snapshot:{inputs:body.inputs,result:{opening_cash:'100',inflow:'0',outflow:'300',closing_cash:'-200',funding_gap:'200',minimum_cash:'-200',daily:body.inputs.lines.map(row=>({...row,balance:'-200'}))},actual_opex:{count:2,total:'50'}},created_at:day+'T08:00:00Z'})}
  else if(p.endsWith('/records')&&method==='GET')response={items:records};
  else if(p.endsWith('/records'))response={id:'record-1',unchanged:false};
  else return route.continue();
  await route.fulfill({json:response});
 });
}
async function login(page,role='head'){
 await page.goto('/login?next='+encodeURIComponent('/finance/calculations?sku='+sku+'&as_of='+day));
 await page.getByRole('combobox',{name:'Роль',exact:true}).selectOption(role);await activate(page,page.getByRole('button',{name:'Открыть демо',exact:true}));
 await page.waitForURL('**/finance/calculations?*');
}
const tabs=[['','Расчётный центр'],['sources','Документы и сверка'],['costs','Расчёт себестоимости'],['economics','Экономика товара'],['procurement','Расчёт закупки'],['launch','Экономика новинки'],['budget','Бюджет и ДДС']];
async function section(page,name){
 const scope=page.getByRole('region',{name:'Объект: Расчётный центр',exact:true}),navigation=scope.getByRole('navigation');
 if(page.viewportSize().width<=600&&!await navigation.isVisible())await activate(page,scope.getByRole('button',{name:/^Раздел: /}));
 await activate(page,navigation.getByRole('link',{name,exact:true}));
}
for(const [tab,title] of tabs)test('visual and actions: '+(tab||'overview'),async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await fixtures(page);await login(page);
 await page.goto('/finance/calculations'+(tab?'/'+tab:'')+'?sku='+sku+'&as_of='+day);
 await expect(page.getByRole('heading',{name:title,exact:true,level:1})).toBeVisible();if(tab==='budget')await expect(page.getByRole('combobox',{name:'Товар',exact:true})).toHaveCount(0);else await expect(page.getByRole('combobox',{name:'Товар',exact:true})).toHaveValue(sku);
 const fill=async values=>{for(const [label,value] of values)await page.getByLabel(label,{exact:true}).fill(value)};
 if(tab==='sources'){
  await activate(page,page.getByRole('button',{name:'Сверить строку'}));await page.getByLabel('Основание решения').fill('Сверены вкус и набор из 6 штук');await activate(page,page.getByRole('button',{name:'Подтвердить связь',exact:true}));await expect(page.getByText('Решение по строке сохранено.')).toBeVisible();await activate(page,page.getByText('Исходные ячейки и решение',{exact:true}));
 }else if(tab==='costs'){
  await fill([['Дата действия',day],['Единица продажи','набор 6 шт.'],['Документ или основание','Сценарий по документам команды'],['Цена за единицу, ₽','280.09']]);await activate(page,page.getByRole('button',{name:'Сохранить версию стоимости',exact:true}));await expect(page.getByText('Версия стоимости сохранена.')).toBeVisible();await activate(page,page.locator('summary').filter({hasText:'Версия 1'}).first());
 }else if(tab==='economics'){
  await fill([['Цена продавца, ₽','1000'],['Удержания, %','30'],['Реклама, %','10'],['Целевая маржа, %','15'],['Логистика площадки / ед., ₽','50'],['Фулфилмент / ед., ₽','20'],['Другие прямые / ед., ₽','0'],['Продажи за период, ед.','100'],['Общие расходы периода, ₽','1000'],['Источник параметров','Сценарий ставок для проверки']]);await activate(page,page.getByRole('button',{name:'Рассчитать',exact:true}));await expect(page.getByText('249,91 ₽',{exact:true})).toBeVisible();
 }else if(tab==='procurement'){
  await page.getByLabel('История спроса').fill(Array.from({length:20},(_,i)=>'2026-10-'+String(i+1).padStart(2,'0')+';5;100').join('\n'));await page.getByLabel('Источник истории',{exact:true}).fill('История наличия для теста');await activate(page,page.getByRole('button',{name:'Рассчитать прогноз',exact:true}));await activate(page,page.getByRole('button',{name:'Подставить средний прогноз в закупку'}));await fill([['Физический запас, ед.','10'],['Зарезервировано, ед.','0'],['Срок поставки, дней','10'],['Страховой период, дней','4'],['Срок годности, дней','180'],['Минимальная партия, ед.','10'],['Кратность заказа, ед.','12'],['Бюджет закупки, ₽','100000']]);await activate(page,page.getByRole('button',{name:'Рассчитать',exact:true}));await expect(page.getByText('Есть риск дефицита до поставок')).toBeVisible();
 }else if(tab==='launch'){
  await fill([['Партия запуска, ед.','100'],['Минимальная партия поставщика, ед.','100'],['Сценарий продаж в месяц, ед.','50'],['Вклад в прибыль на единицу, ₽','100'],['Разработка и запуск, ₽','1000'],['Дополнительная логистика, ₽','100'],['Дополнительный оборотный капитал, ₽','200'],['Источник параметров','КП и сценарий запуска']]);await activate(page,page.getByRole('button',{name:'Добавить оценку'}));await fill([['Дегустатор','Анна'],['Оценка','4']]);await activate(page,page.getByRole('button',{name:'Рассчитать',exact:true}));await expect(page.getByText(/Органолептика: 80%/)).toBeVisible();
 }else if(tab==='budget'){
  await fill([['Конец периода','2026-10-31'],['Деньги на начало, ₽','100'],['Основание бюджета','Сценарий выплат октября'],['Сумма, ₽','300'],['Номер платежа или этапа','invoice-1'],['Документ','Счёт поставщика 118']]);await activate(page,page.getByRole('button',{name:'Рассчитать движение денег'}));await expect(page.getByText(/План содержит кассовый разрыв/)).toBeVisible();await activate(page,page.getByRole('button',{name:'Сохранить сценарий бюджета',exact:true}));await expect(page.getByRole('status').filter({hasText:'Сценарий бюджета сохранён.'}).last()).toBeVisible();await expect(page.getByText('2026-10-22 — 2026-10-31 · Сценарий выплат октября',{exact:true})).toBeVisible();
 }
 await expect.poll(()=>page.evaluate(width=>document.documentElement.scrollWidth<=width&&document.body.getBoundingClientRect().width<=width,page.viewportSize().width)).toBe(true);
 if(page.viewportSize().width<=600){
  const problems=await page.evaluate(width=>[...document.querySelectorAll('main p,main h1,main h2,main summary,main label,main td')].filter(element=>{const box=element.getBoundingClientRect();return box.width>1&&box.height>1&&(element.scrollWidth>element.clientWidth+2||box.right>width+.5)}).map(element=>({tag:element.tagName,text:element.textContent.slice(0,100)})),page.viewportSize().width);
  expect(problems).toEqual([]);
 }
 await page.addScriptTag({path:path.join(root,'node_modules/.pnpm/axe-core@4.13.0/node_modules/axe-core/axe.min.js')});
 const violations=await page.evaluate(async()=>{const results=await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}});return results.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.map(n=>n.target)}))});
 expect(violations).toEqual([]);expect(errors).toEqual([]);await page.screenshot({path:path.join(shots,info.project.name+'-'+(tab||'overview')+'.png'),fullPage:true});
});
test('viewer cannot read the calculation workspace',async({page})=>{await login(page,'viewer');await expect(page.getByRole('heading',{name:'Недостаточно прав доступа'})).toBeVisible();expect(await page.getByRole('heading',{name:'Готовность расчётов'}).count()).toBe(0)});
test('large calculation lists stay compact and search their full data',async({page},info)=>{
 await fixtures(page);
 await page.route('**/api/calculation-center?**',route=>route.fulfill({json:{as_of:day,total:89,missing:89,can_write:true,items:Array.from({length:89},(_,index)=>({...product,id:'review-'+index,code:'REVIEW-'+index,name:'Синтетический товар '+index}))}}));
 await page.route('**/api/v2/sales/abc?**',route=>route.fulfill({json:{since:day,until:day,complete:true,matrix:{},groups:[],items:[]}}));
 await page.route('**/api/calculation-center/rows?**',route=>{
  const query=new URL(route.request().url()).searchParams,offset=Number(query.get('offset')||0),limit=Number(query.get('limit')||15);
  return route.fulfill({json:{total:122,offset,limit,issues_summary:[{issue:'Нужно подтвердить дату действия стоимости',count:122}],items:Array.from({length:Math.min(limit,122-offset)},(_,index)=>({id:'synthetic-'+(offset+index),import_id:'batch-1',kind:'cost',sheet:'Синтетическая стоимость',source_line:offset+index+7,payload:{name:'Синтетическая строка '+(offset+index),code:'REVIEW-'+(offset+index),cost:'281',raw:{}},issues:['Нужно подтвердить дату действия стоимости'],sku_id:null,status:'review',version:1,resolution:{}}))}});
 });
 await login(page);
 await expect(page.locator('tr[data-ui=record-card]')).toHaveCount(15);
 if(page.viewportSize().width===390)expect(await page.evaluate(()=>document.documentElement.scrollHeight)).toBeLessThan(8000);
 await page.getByLabel('Поиск по ассортименту').fill('REVIEW-88');await expect(page.locator('tr[data-ui=record-card]')).toHaveCount(1);await expect(page.getByRole('cell',{name:/Синтетический товар 88/})).toBeVisible();
 await page.getByLabel('Поиск по ассортименту').fill('');await activate(page,page.getByRole('button',{name:'Показать ещё 15',exact:true}));await expect(page.locator('tr[data-ui=record-card]')).toHaveCount(30);
 await page.goto('/finance/calculations/sources?as_of='+day);
 await expect(page.locator('article[data-ui=record-card]')).toHaveCount(15);
 await expect(page.getByText('Нужно подтвердить дату действия стоимости — 122 строк')).toBeVisible();
 await expect(page.getByText(/Нужно подтвердить дату действия стоимости/)).toHaveCount(1);
 await activate(page,page.getByRole('button',{name:'Показать ещё 15',exact:true}));await expect(page.locator('article[data-ui=record-card]')).toHaveCount(30);
 expect(await page.evaluate(width=>document.documentElement.scrollWidth<=width,page.viewportSize().width)).toBe(true);
 await page.screenshot({path:path.join(shots,info.project.name+'-large-sources.png'),fullPage:true});
});
test('section picker, full-width filters and task action stay usable',async({page})=>{
 await fixtures(page);await login(page);const width=page.viewportSize().width;
 if(width<=600){
  await expect(page.locator('[data-ui=quick-add]')).toBeHidden();
 }
 await section(page,'Расчёт себестоимости');
 await expect(page.getByRole('heading',{name:'Расчёт себестоимости',level:1})).toBeVisible();
 expect(new URL(page.url()).searchParams.get('sku')).toBe(sku);expect(new URL(page.url()).searchParams.get('as_of')).toBe(day);
 if(width<=600){
  const input=page.getByLabel('Наименование',{exact:true});await expect(input).toBeVisible();expect((await input.boundingBox()).width).toBeGreaterThan(width-100);
  await input.fill('Изменённый черновик товара');
  const cancelDialog=page.waitForEvent('dialog'),cancelNavigation=section(page,'Документы и сверка');
  await (await cancelDialog).dismiss();await cancelNavigation;
  await expect(input).toHaveValue('Изменённый черновик товара');await expect(page.getByRole('heading',{name:'Расчёт себестоимости',level:1})).toBeVisible();
  const acceptDialog=page.waitForEvent('dialog'),acceptNavigation=section(page,'Документы и сверка');
  await (await acceptDialog).accept();await acceptNavigation;
  for(const label of ['Документ','Блок','Состояние']){const control=page.getByRole('combobox',{name:label,exact:true});await expect(control).toBeVisible();expect((await control.boundingBox()).width).toBeGreaterThan(width-64)}
 }
 await activate(page,page.getByRole('button',{name:'Создать',exact:true}));await expect(page.getByRole('dialog')).toBeVisible();
 if(width<=600){const submit=page.getByRole('dialog').getByRole('button',{name:'Создать задачу',exact:true});await expect(submit).toHaveCSS('position','static');await submit.scrollIntoViewIfNeeded();await expect(submit).toBeInViewport()}
 await activate(page,page.getByRole('button',{name:'Закрыть',exact:true}));
});
