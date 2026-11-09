// All bank values are synthetic, and every write is intercepted in the browser.
import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import overlap from '../../ui-check/card-overlap.cjs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..'),shots=path.join(root,'artifacts/ui-shots/cash-synthetic-20261022');mkdirSync(shots,{recursive:true});
const baseRow={id:'00000000-0000-4000-8000-000000000001',version:1,paid_on:'2026-10-22',period:'2026-10-01',amount:'123.45',account:'synthetic',direction:'out',kind:'opex',category_code:'services',category:'Услуги',counterparty:'Синтетический контрагент с длинным названием для проверки переноса',note:'Синтетический комментарий к расходной операции',planned:false,review:false,vat:null,links:{},source:{}};
const categories=[['services','Услуги','opex'],['rent','Аренда','opex'],['ads','Реклама','opex'],['fulfillment','Фулфилмент','opex'],['delivery','Логистика до склада','opex'],['tax','Налоги','tax'],['income','Поступления площадок','marketplace_income']].map(([code,name,kind])=>({code,name,kind}));
async function activate(page,target){if(page.viewportSize().width<=700)await target.tap();else await target.click()}
async function fixtures(page){
 let rows=Array.from({length:16},(_,i)=>({...baseRow,id:'00000000-0000-4000-8000-'+String(i+1).padStart(12,'0'),counterparty:baseRow.counterparty+' '+(i+1)}));
 await page.route('**/api/calculation-center/imports',route=>route.fulfill({json:{items:[{id:'source',name:'Синтетический документ команды'}]}}));
 await page.route('**/api/v2/finance/cash-ledger**',async route=>{
  const request=route.request(),url=new URL(request.url()),p=url.pathname.replace('/api/v2/finance/cash-ledger',''),method=request.method(),body=['POST','PUT','PATCH'].includes(method)?request.postDataJSON():null;
  const imported={id:'import',version:1,applied:false,name:'Синтетическая выписка',operations:2,needs_classification:1,invalid_rows:1,balance_differences:1,accounts:[{code:'synthetic',name:'Синтетический счёт'}],issues:[{sheet:'csv',line:3,account:'synthetic',problems:[{column:'F',code:'invalid_money'}]}],balances:[],reports:[],payroll_access:false};
  let result;
  if(p==='/dictionary')result={accounts:[{code:'synthetic',name:'Синтетический счёт',version:1}],categories,payroll_access:false};
  else if(p==='/policy')result={version:0,ads_source:'unresolved',can_edit:false};
  else if(!p&&method==='POST'){const row={...baseRow,...body};rows=[row,...rows];result=row}
  else if(!p){const offset=Number(url.searchParams.get('offset')||0);result={items:rows.slice(offset,offset+15).map(row=>({...row,review:url.searchParams.get('review')==='true'})),offset,count:rows.length,has_more:offset+15<rows.length,payroll_access:false,protected_review_count:2,since:'2026-10-01',until:'2026-10-31'}}
  else if(p==='/analytics'){const months=Array.from({length:13},(_,i)=>({period:new Date(Date.UTC(2025,10+i,1)).toISOString().slice(0,10),actual:'123.45',plan:'150.00',categories:[{category:'Услуги',actual:'123.45',plan:'150.00',difference:'-26.55'}]}));result={since:'2025-11-01',until:'2026-11-30',matrix:months,review_count:2,accrual:{count:1,opex:'123.45',financial_expense:'0',bank_ads:'0',ads_source:'unresolved'},cashflow:[{code:'synthetic',name:'Синтетический счёт',opening:'1000.00',closing:null,calculated_closing:'1500.00',opening_verified:true,movement_coverage_complete:false,unresolved_rows:2,planned_30:'100.00',planned_60:'200.00',forecast:null,months:months.map(m=>({period:m.period,opening:'1000.00',income:'623.45',payments:'123.45',closing:'1500.00'}))}]}}
  else if(p==='/imports')result={items:[imported]};
  else if(p==='/imports/source')result=imported;
  else if(p==='/imports/import/apply')result={created:2,invalid:1,unchanged:false};
  else if(p==='/recurring')result={id:body.id,created:12};
  else if(p==='/paste/preview')result={items:[{line:1,operation:{paid_on:'2026-10-22',period:'2026-10-01',amount:'200.01',category_code:'services',kind:'opex',counterparty:'Synthetic paste',note:''},errors:[]},{line:2,operation:null,errors:['Дата не распознана']}]};
  else if(p==='/payouts')result={proposals:[{receipt:{id:'receipt',version:1,day:'2026-10-22',amount:'1234.56',account:'synthetic',channel:'WB'},expected:{id:'expected',version:2,day:'2026-10-20',amount:'1234.56',channel:'WB'}}],unmatched_receipts:[{id:'unmatched',day:'2026-10-22',channel:'Ozon',amount:'700.01'}],unmatched_periods:[]};
  else if(p==='/payouts/confirm')result={id:'receipt',unchanged:false};
  else if(p.endsWith('/history'))result={items:[]};
  else throw new Error('Missing synthetic cash route '+p);
  await route.fulfill({json:result});
 });
}
async function login(page){await page.goto('/login?next=/finance/expenses');await activate(page,page.getByRole('button',{name:'Открыть демо',exact:true}));await page.waitForURL('**/finance/expenses');await expect(page.getByLabel('Поиск операции')).toBeVisible({timeout:15000})}
async function probe(page,info,name){
 const width=page.viewportSize().width;
 expect(await page.evaluate(width=>document.documentElement.scrollWidth<=width, width)).toBe(true);
 expect((await page.evaluate(overlap.cardOverlap)).issues).toEqual([]);
 await page.addScriptTag({path:path.join(root,'node_modules/.pnpm/axe-core@4.13.0/node_modules/axe-core/axe.min.js')});
 const violations=await page.evaluate(async()=>(await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})));
 expect(violations).toEqual([]);
 await page.screenshot({path:path.join(shots,info.project.name+'-'+name+'.png'),fullPage:true});
}
for(const [mode,label] of [['journal','Журнал'],['matrix','По статьям'],['cashflow','Движение денег'],['imports','Выписка'],['review','На проверке'],['payouts','Сверка']])test('cash visual '+mode,async({page},info)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await fixtures(page);await login(page);if(mode!=='journal')await activate(page,page.getByRole('button',{name:label,exact:true}));
 if(mode==='journal'){const operations=page.getByRole('region',{name:'Операции журнала',exact:true});await expect(operations.locator('tbody > tr')).toHaveCount(15);await activate(page,operations.getByRole('button',{name:baseRow.counterparty+' 1',exact:true}));await expect(operations.getByText(baseRow.note,{exact:true})).toBeVisible()}
 else if(mode==='matrix'){if(page.viewportSize().width<=700)await activate(page,page.locator('details').filter({hasText:'2025-11'}).first().locator('summary'));else await expect(page.getByRole('region',{name:'Матрица статей'})).toBeVisible()}
 else if(mode==='imports'){await page.getByLabel('Документ выписки').selectOption('source');await activate(page,page.getByRole('button',{name:'Проверить документ',exact:true}));await expect(page.getByRole('button',{name:'Применить проверенные операции'})).toBeVisible()}
 else if(mode==='payouts')await expect(page.getByRole('button',{name:'Подтвердить сопоставление'})).toBeVisible();
 await probe(page,info,mode);expect(errors).toEqual([]);
});
test('cash forms save only intercepted synthetic operations',async({page},info)=>{
 await fixtures(page);await login(page);await activate(page,page.getByRole('button',{name:'Добавить расход',exact:true}));await page.getByLabel('Сумма, ₽',{exact:true}).fill('123,45');await probe(page,info,'quick-form');await activate(page,page.getByRole('button',{name:'Сохранить операцию',exact:true}));await expect(page.getByRole('status').filter({hasText:'Данные сохранены.'}).last()).toBeVisible();
 await activate(page,page.getByRole('button',{name:'Меню страницы',exact:true}));await activate(page,page.getByRole('button',{name:'Повторяющийся платёж',exact:true}));await page.getByLabel('Сумма регулярного платежа, ₽',{exact:true}).fill('100,01');await probe(page,info,'recurring-form');await activate(page,page.getByRole('button',{name:'Создать плановые платежи',exact:true}));await expect(page.getByRole('dialog')).toHaveCount(0);
 await activate(page,page.getByRole('button',{name:'Меню страницы',exact:true}));await activate(page,page.getByRole('button',{name:'Вставить из Excel',exact:true}));await page.getByLabel('Строки из Excel').fill('22.10.2026\t200,01\tуслуги\tSynthetic\ninvalid\t10\tуслуги');await activate(page,page.getByRole('button',{name:'Проверить вставленные строки'}));await expect(page.getByRole('button',{name:'Сохранить проверенные строки · 1'})).toBeVisible();await probe(page,info,'paste-form');await activate(page,page.getByRole('button',{name:'Сохранить проверенные строки · 1'}));await expect(page.getByRole('dialog')).toHaveCount(0);
 // Only synthetic API capabilities are changed to inspect the private owner's
 // balance form; authentication boundaries are covered by backend tests.
 await page.route('**/api/v2/finance/cash-ledger/dictionary',route=>route.fulfill({json:{accounts:[{code:'synthetic',name:'Синтетический счёт',version:1}],categories,payroll_access:true}}));
 await page.route('**/api/v2/finance/cash-ledger/accounts/synthetic',route=>route.fulfill({json:route.request().method()==='GET'?{code:'synthetic',name:'Синтетический счёт',version:1,opening_on:'2026-10-01',opening_balance:'1000.00',opening_verified:false}:{code:'synthetic',version:2,opening_verified:true}}));
 await page.reload();await activate(page,page.getByRole('button',{name:'Движение денег',exact:true}));await activate(page,page.getByRole('button',{name:'Указать входящий остаток'}));await page.getByLabel('Входящий остаток, ₽').fill('1000,01');await page.getByLabel('Основание подтверждения остатка').fill('Синтетическая проверка формы');await probe(page,info,'opening-form');await activate(page,page.getByRole('button',{name:'Подтвердить входящий остаток',exact:true}));await expect(page.getByRole('dialog')).toHaveCount(0);
});
test('personal setup reads the fragment and posts its synthetic secret only in the body',async({page},info)=>{
 const token='synthetic-setup-token-for-browser-test-only';let body;
 await page.route('**/api/health',route=>route.fulfill({json:{demo:false}}));await page.route('**/api/auth/local/setup',route=>{body=route.request().postDataJSON();return route.fulfill({status:400,json:{detail:'Синтетическая проверка формы'}})});
 await page.goto('/login#setup='+token);await expect(page.getByLabel('Новый пароль',{exact:true})).toBeVisible();expect(page.url()).not.toContain(token);await page.getByLabel('Новый пароль',{exact:true}).fill('synthetic-browser-password');await page.getByLabel('Повторите пароль',{exact:true}).fill('synthetic-browser-password');await activate(page,page.getByRole('button',{name:'Сохранить пароль и войти'}));await expect(page.getByText('Синтетическая проверка формы',{exact:true})).toBeVisible();expect(body).toEqual({token,password:'synthetic-browser-password'});await probe(page,info,'owner-setup');
});
