import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import overflow from '../../ui-check/page-overflow.cjs';
import overlap from '../../ui-check/card-overlap.cjs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..'),shots=path.join(root,'artifacts/ui-shots/sales-analytics-20261023');mkdirSync(shots,{recursive:true});
function trends(since,until,empty=false){const days=Math.round((Date.parse(until)-Date.parse(since))/86400000)+1,dayAt=(offset)=>new Date(Date.parse(since)+offset*86400000).toISOString().slice(0,10),count=empty?0:20;
 return {since,until,previous:{since:dayAt(-days),until:dayAt(-1)},days,stop_days:Math.min(14,days),complete:false,previous_complete:true,active_only:true,half:2,weeks:[dayAt(-days),dayAt(-3),since,dayAt(days-3)],step:30,min_units:20,short_days:21,short:0,
 statuses:['stopped','down','up','new','steady','few'].map(key=>({key,name:key==='up'?'Растёт':key,count:key==='up'?count:0})),providers:[{key:'wb',name:'WB',complete:false,previous_complete:true},{key:'ozon',name:'Ozon',complete:true,previous_complete:true}],
 timeline:Array.from({length:days},(_,i)=>({day:dayAt(i),values:{wb:{units:i===0?null:i+3,revenue:i===0?null:String((i+3)*1000.25)},ozon:{units:i===0?0:2,revenue:String(i===0?0:500)}}})),
 items:Array.from({length:count},(_,i)=>({id:'active-'+i,code:'ACTIVE-'+i,name:'Активный товар '+i+' с длинным названием для проверки аналитики',photo_url:null,status:'up',units:[5,4,10,5],before:9,after:15,change:67,revenue_before:'900.25',revenue_after:'1500.75',channels:[{provider:'wb',name:'WB',before:9,after:15,change:67,status:'up',stock:null,days:null,out:false}],short:false,out_of_stock:false}))};
}
const effect={since:'2026-07-25',until:'2026-10-22',weeks:13,step:5,min_units:5,active_only:true,counts:{better:20,worse:0,same:0,early:0},items:Array.from({length:20},(_,i)=>({id:'active-'+i,name:'Товар '+i+' · длинное название в выводе о влиянии цены',code:'ACTIVE-'+i,photo_url:null,provider:i%2?'ozon':'wb',channel:i%2?'Ozon':'WB',week:'2026-09-01',week_end:'2026-09-07',price_before:'1000',price_after:'1500',price_change:50,buyer_before:'800',buyer_after:'1200',buyer_change:50,units_before:'20',units_after:'15',units_change:-25,revenue_before:'9876543.25',revenue_after:'12345678.75',revenue_change:12.5,market_change:0,versus_market:12.5,verdict:'better',conclusion:{demand:'down',revenue:'up',confidence:i?'observed':'preliminary',title:'Продажи в штуках снизились, выручка выросла',text:i?'После повышения цены выручка выросла при меньшем количестве продаж.':'Периоды загружены не полностью; сравнение может измениться после догрузки.'}}))};
test.beforeEach(async({page})=>{
 page.forbiddenWrites=[];page.executionErrors=[];page.dateRequests=[];
 page.on('pageerror',()=>page.executionErrors.push('pageerror'));
 await page.route('**/api/**',route=>{if(!['GET','HEAD','OPTIONS'].includes(route.request().method())&&!new URL(route.request().url()).pathname.endsWith('/auth/demo')){page.forbiddenWrites.push(new URL(route.request().url()).pathname);return route.abort();}return route.continue();});
 await page.route('**/api/v2/sales/trends**',route=>{const params=new URL(route.request().url()).searchParams,since=params.get('since')||'2026-09-10',until=params.get('until')||'2026-09-19';page.dateRequests.push({since,until});return route.fulfill({json:trends(since,until,since==='2026-01-01')});});
 await page.route('**/api/v2/sales/price-effect',route=>route.fulfill({json:effect}));
});
test.afterEach(async({page})=>{expect(page.forbiddenWrites).toEqual([]);expect(page.executionErrors).toEqual([])});
async function login(page){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForURL('**/');}
async function openDates(page){if(!await page.getByLabel('Дата начала',{exact:true}).isVisible())await page.getByText('Свои даты',{exact:true}).click()}
async function probe(page,info,name){const geometry=await page.evaluate(overflow.pageOverflow);expect(geometry.S).toBeLessThanOrEqual(geometry.W+1);expect(geometry.out).toEqual([]);expect((await page.evaluate(overlap.cardOverlap)).issues).toEqual([]);await page.addScriptTag({path:path.join(root,'node_modules/.pnpm/axe-core@4.13.0/node_modules/axe-core/axe.min.js')});expect(await page.evaluate(async()=>(await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})))).toEqual([]);await page.screenshot({path:path.join(shots,info.project.name+'-'+name+'.png'),fullPage:true});}
test('trend dates platform chart and missing versus zero values',async({page},info)=>{
 await login(page);await page.goto('/sales/trends?from=2026-09-10&to=2026-09-19');const chart=page.getByRole('region',{name:'График продаж по площадкам',exact:true});await expect(chart).toBeVisible();
 await expect(page.getByLabel('Дата начала',{exact:true})).toHaveValue('2026-09-10');await probe(page,info,'trends-chart');
 await chart.getByText('Данные графика по дням',{exact:true}).click();await expect(chart.getByText('Нет загрузки',{exact:true})).toHaveCount(1);await expect(chart.getByText('0 шт.',{exact:true})).toHaveCount(1);
 await chart.getByRole('button',{name:'Выручка',exact:true}).click();await chart.getByRole('group',{name:'Площадки на графике'}).getByRole('button',{name:'WB',exact:true}).click();await probe(page,info,'trends-revenue');
 await openDates(page);await page.getByLabel('Дата начала',{exact:true}).fill('2026-09-01');await page.getByLabel('Дата окончания',{exact:true}).fill('2026-09-14');await page.getByRole('button',{name:'Применить период',exact:true}).click();
 await expect(page).toHaveURL(/from=2026-09-01&to=2026-09-14/);await expect(page.getByText(/Период: 2026-09-01 — 2026-09-14/)).toBeVisible();expect(page.dateRequests).toContainEqual({since:'2026-09-01',until:'2026-09-14'});
});
test('price conclusions and readable money values',async({page},info)=>{
 await login(page);await page.goto('/sales/price-effect');const region=page.getByRole('region',{name:'Изменения цены',exact:true});await expect(region).toBeVisible();await expect(region.getByText('Продажи в штуках снизились, выручка выросла',{exact:true}).first()).toBeVisible();await expect(region.getByText('Предварительный вывод',{exact:true})).toBeVisible();
 const rows=region.locator('tbody tr:not(.fat-paged-more)');if(info.project.name.startsWith('mobile-')&&info.project.use.viewport.width<=650){await expect(rows).toHaveCount(15);await page.getByRole('button',{name:'Показать ещё 5',exact:true}).click();await expect(rows).toHaveCount(20)}
 await probe(page,info,'price-conclusions');
});
test('empty period keeps date controls and validates reversed dates',async({page},info)=>{
 await login(page);await page.goto('/sales/trends?from=2026-01-01&to=2026-01-01');await expect(page.getByText('Продаж активных товаров за выбранные периоды нет',{exact:true})).toBeVisible();
 await openDates(page);await page.getByLabel('Дата начала',{exact:true}).fill('2026-09-20');await page.getByLabel('Дата окончания',{exact:true}).fill('2026-09-10');const before=page.dateRequests.length;await page.getByRole('button',{name:'Применить период',exact:true}).click();await expect(page.getByText('Дата начала должна быть не позже даты окончания.',{exact:true})).toBeVisible();expect(page.dateRequests).toHaveLength(before);await probe(page,info,'empty-period');
});
