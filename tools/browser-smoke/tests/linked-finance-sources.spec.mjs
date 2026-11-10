import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

// Only authentication touches the isolated fixture API. All finance calls, including
// writes, are intercepted here; the browser never fetches a real Google workbook.
const output=fileURLToPath(new URL('../../../artifacts/linked-finance-sources/screenshots/',import.meta.url));
const cash='/api/v2/finance/cash-ledger',sources=cash+'/linked-sources';
const sourceId='ac433232-4f41-4525-974d-7c382775937e';
const original={id:sourceId,name:'Финансы команды',url:'https://docs.google.com/spreadsheets/d/synthetic-finance/edit',version:3,enabled:false,private:true,profile:'team_finance_v1',selected_sheets:['затраты факт','план затрат','ДДС'],account_mapping:{},schedule:{hour:9,minute:0,timezone:'Europe/Moscow'},last_checked_at:'2026-11-10T07:00:00Z',last_success_at:'2026-11-10T07:00:00Z',last_changed_at:'2026-11-10T07:00:00Z',last_error_code:null,next_run_at:null,factual_data_date:'2026-11-03',latest_run_id:'run-1',initial_accepted_at:null,status:'needs_initial_review'};
const dictionary={payroll_access:true,accounts:[{code:'bank',name:'Расчётный счёт',version:1}],categories:[{code:'services',name:'Услуги',kind:'opex',direction:'out',pnl_code:'company_opex',version:0,active:true},{code:'income',name:'Прочие поступления',kind:'other_income',direction:'in',pnl_code:null,version:0,active:true},{code:'loan',name:'Займы',kind:'financing',direction:'both',pnl_code:null,version:0,active:true}],pnl_targets:[{code:'company_opex',name:'Общие расходы'}]};
const fresh={id:'new',target_type:'operation',action:'new',reason:null,before:null,after:{paid_on:'2026-11-03',period:'2026-11-01',amount:'100.01',account:'bank',direction:'out',kind:'opex',category_code:'services',category:'Услуги',counterparty:'Новый сервис',source:{label:'Услуги из файла',sheet:'затраты факт',line:2}},target_id:null,target_version:null,issues:[],selected_default:true,can_apply:true};
const changed={...fresh,id:'changed',action:'changed',selected_default:false,before:{amount:'200.02'},after:{...fresh.after,amount:'250.03',counterparty:'Изменённый сервис'},target_id:'payment',target_version:8};
const protectedRow={...changed,id:'protected',action:'conflict',reason:'expense_payment_linked',after:{...fresh.after,counterparty:'Оплата согласованной заявки'},can_apply:false};
const unknown={...fresh,id:'unmapped',action:'invalid',reason:'unknown_category',selected_default:false,can_apply:false,after:{...fresh.after,category_code:'unclassified',kind:'unclassified',category:'Лаборатория',counterparty:'Лабораторные услуги',source:{...fresh.after.source,label:'Лаборатория',line:5}}};
const missing={...changed,id:'missing',action:'conflict',reason:'missing_from_source',review_action:'acknowledge_missing',after:{...changed.after,counterparty:'Прежний сервис',source:{...changed.after.source,label:'Прежний сервис'}}};
const review=page=>page.getByRole('dialog',{name:'Проверка финансовой таблицы',exact:true});

function harness(page,{listed=true,rejectApply=false,missingRow=false}={}){
 const state={listed,ready:true,mapped:false,run:1,source:structuredClone(original),create:[],rules:[],checks:[],syncs:[],applies:[],unexpected:[]};
 const preview=()=>({id:'run-'+state.run,source_id:sourceId,source_version:state.source.version,preview_hash:String(state.run).repeat(64),can_apply:true,factual_data_date:'2026-11-03',summary:{new:state.mapped?2:1,changed:1,conflicts:missingRow?2:1,invalid:state.mapped?0:1,unchanged:2},rows:[fresh,changed,protectedRow,...(missingRow?[missing]:[]),state.mapped?{...unknown,action:'new',reason:null,selected_default:true,can_apply:true,after:{...unknown.after,kind:'opex',category_code:'services',category:'Услуги'}}:unknown],semantic_errors:[{sheet:'Прибыль',cell:'D4',code:'#REF!',blocking:false}],source_warnings:[],balances:[{sheet:'ДДС',line:9,account:'bank',expected:'1000.00',observed:'990.00',difference:'-10.00'}]});
 const readySource=()=>({...state.source,status:state.ready?'needs_initial_review':'queued',latest_run_id:state.ready?'run-'+state.run:null});
 const install=async()=>{
  await page.route('**/api/v2/finance/cash-ledger**',async route=>{
   const req=route.request(),url=new URL(req.url()),pathname=url.pathname,method=req.method(),body=method==='GET'?null:req.postDataJSON();
   const respond=(json,status=200)=>route.fulfill({status,json});
   if(pathname===cash+'/dictionary'&&method==='GET')return respond(dictionary);
   if(pathname===cash+'/imports'&&method==='GET')return respond({items:[]});
   if(pathname===cash+'/rules/labels'&&method==='GET')return respond({items:[]});
   if(pathname===cash+'/rules'&&method==='GET')return respond({items:state.rules});
   if(pathname===cash+'/rules/label/preview'&&method==='POST'){state.checks.push(body);return respond({preview_hash:'rule-cas-hash',id:null,version:0,operations:0,monthly_plans:0,amounts:{actual:'0.00',plan:'0.00',combined:'0.00'},protected_count:1})}
   if(pathname===cash+'/rules/label'&&method==='POST'){state.rules.push({...body,id:'rule',version:1,match_text:'private-encoded-key'});state.mapped=true;return respond({reclassified:0,version:1})}
   if(pathname===sources&&method==='GET')return respond({items:state.listed?[readySource()]:[]});
   if(pathname===sources&&method==='POST'){state.create.push(body);state.listed=true;state.ready=false;state.source={...state.source,...body};return respond(readySource(),201)}
   if(pathname===sources+'/'+sourceId&&method==='PATCH'){state.source={...state.source,...body,version:state.source.version+1};return respond(readySource())}
   if(pathname===sources+'/'+sourceId+'/sync'&&method==='POST'){state.syncs.push(body);state.run++;state.ready=true;return respond({id:'job-'+state.run,state:'queued',source_id:sourceId,source_version:state.source.version},202)}
   if(pathname===sources+'/'+sourceId+'/runs'&&method==='GET')return respond({items:state.ready?[{...preview(),created_at:'2026-11-10T07:00:00Z',applied_rows:0}]:[],job:state.ready?null:{id:'job',state:'queued'}});
   if(pathname.startsWith(sources+'/runs/')&&pathname.endsWith('/preview')&&method==='GET')return respond(preview());
   if(pathname.startsWith(sources+'/runs/')&&pathname.endsWith('/apply')&&method==='POST'){
    state.applies.push(body);if(rejectApply)return respond({detail:'Источник изменился — обновите сравнение'},409);
    state.source={...state.source,enabled:state.source.enabled||body.activate,initial_accepted_at:'2026-11-10T08:00:00Z',version:state.source.version+1};
    return respond({id:'apply',source_id:sourceId,created:body.selected_rows.filter(id=>['new','unmapped'].includes(id)).length,changed:body.selected_rows.includes('changed')?1:0,unchanged:2,enabled:state.source.enabled,version:state.source.version});
   }
   if(method==='GET')return respond({items:[],total:0,count:0,amount:'0.00',summary:{income:'0.00',expense:'0.00',balance:'0.00'}});
   state.unexpected.push({pathname,method});return respond({detail:'Unexpected synthetic finance write'},500);
  });
  await page.route('**/api/calculation-center/imports',route=>route.fulfill({json:{items:[]}}));
 };
 return {state,install};
}
async function login(page){
 await page.goto('/login?next='+encodeURIComponent('/finance/expenses?tab=imports'));
 await page.getByLabel('Логин',{exact:true}).fill('finance-desktop-requests');
 await page.getByLabel('Пароль',{exact:true}).fill('Synthetic-finance-management-2026');
 await page.getByRole('button',{name:'Войти',exact:true}).click();
 await expect(page.getByRole('button',{name:'Уведомления',exact:true})).toBeVisible();
 await page.goto('/finance/expenses?tab=imports');
 await expect(page.getByRole('region',{name:'Связанные финансовые таблицы',exact:true})).toBeVisible();
}
async function bounds(page,region){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 const box=await region.boundingBox();expect(box.x).toBeGreaterThanOrEqual(-1);expect(box.x+box.width).toBeLessThanOrEqual(page.viewportSize().width+1);
 const bad=await region.locator('input:not([type=checkbox]), select, button').evaluateAll(nodes=>nodes.filter(node=>node.getClientRects().length).filter(node=>{const b=node.getBoundingClientRect();return b.width>innerWidth+1||b.left< -1||b.right>innerWidth+1}).map(node=>({tag:node.tagName,text:node.textContent?.slice(0,60)})));
 expect(bad).toEqual([]);
}
async function screenshot(page,info,label){mkdirSync(output,{recursive:true});await page.screenshot({path:path.join(output,info.project.name+'-'+label+'.png'),fullPage:true})}

test('source creation, queued preview, scoped rule CAS and explicit changed-row activation',async({page},info)=>{
 test.setTimeout(90000);const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const {state,install}=harness(page,{listed:false});await install();await login(page);
 await page.getByRole('button',{name:'Подключить таблицу',exact:true}).click();
 const editor=page.getByRole('dialog',{name:'Подключить финансовую таблицу',exact:true});
 await editor.getByLabel('Ссылка на Google-таблицу',{exact:true}).fill(original.url);
 await expect(editor.getByLabel('Время ежедневной проверки, Москва',{exact:true})).toHaveValue('09:00');
 await bounds(page,editor);await screenshot(page,info,'source-form');
 await editor.getByRole('button',{name:'Подключить и подготовить сравнение',exact:true}).click();
 await expect(review(page)).toBeVisible();await expect(review(page).getByRole('status')).toContainText('Читаем таблицу');
 expect(state.create).toHaveLength(1);expect(state.create[0]).toMatchObject({private:true,profile:'team_finance_v1',selected_sheets:['затраты факт','план затрат','ДДС'],schedule:{hour:9,minute:0,timezone:'Europe/Moscow'}});expect(state.applies).toEqual([]);
 state.ready=true;
 await expect(review(page).getByRole('button',{name:'Выбрать статью',exact:true})).toBeEnabled({timeout:15000});
 await review(page).getByRole('button',{name:'Выбрать статью',exact:true}).click();
 await review(page).getByRole('combobox',{name:/^Статья системы для «Лаборатория»/}).selectOption('services');
 await review(page).getByRole('button',{name:'Проверить влияние правила',exact:true}).click();
 await expect(review(page).getByRole('region',{name:'Влияние правила',exact:true})).toBeVisible();expect(state.rules).toEqual([]);expect(state.applies).toEqual([]);
 await review(page).getByRole('button',{name:'Подтвердить правило',exact:true}).click();
 await expect.poll(()=>state.syncs.length).toBe(1);
 expect(state.rules[0]).toMatchObject({source_id:sourceId,label:'Лаборатория',direction:'out',category_code:'services',kind:'opex',applies_to:'all',version:1,preview_hash:'rule-cas-hash'});
 expect(state.checks[0].version).toBe(0);expect(state.syncs[0].version).toBe(3);
 await expect(review(page).getByText('Выбрано строк: 2.',{exact:false})).toBeVisible({timeout:15000});
 const changedChoice=review(page).getByRole('checkbox',{name:/Изменённый сервис/});await expect(changedChoice).not.toBeChecked();
 await expect(review(page).getByRole('checkbox',{name:/Оплата согласованной заявки/})).toBeDisabled();
 await expect(review(page).getByRole('checkbox',{name:'После применения включить ежедневную проверку',exact:true})).not.toBeChecked();
 await changedChoice.check();await bounds(page,review(page));await screenshot(page,info,'source-review');
 await review(page).getByRole('checkbox',{name:'После применения включить ежедневную проверку',exact:true}).check();
 await review(page).getByRole('button',{name:'Применить выбранные и включить проверку',exact:true}).click();
 await expect(review(page)).not.toBeVisible();expect(state.applies).toHaveLength(1);
 expect(state.applies[0]).toMatchObject({source_version:3,preview_hash:'2'.repeat(64),selected_rows:['changed','new','unmapped'],activate:true});expect(state.applies[0].request_key).toMatch(/^[0-9a-f-]{36}$/);
 expect(state.unexpected).toEqual([]);expect(errors).toEqual([]);
});

test('stale preview keeps explicit selection and prevents duplicate application',async({page},info)=>{
 const {state,install}=harness(page,{rejectApply:true,missingRow:true});await install();await login(page);
 await page.getByRole('button',{name:'Проверить изменения',exact:true}).click();
 const choice=review(page).getByRole('checkbox',{name:/Изменённый сервис/});await choice.check();
 await expect(review(page).getByText('Подтвердить отсутствие',{exact:true})).toBeVisible();
 await expect(review(page).getByText(/Подтверждение сохранит платёж в журнале/)).toBeVisible();
 await review(page).getByRole('button',{name:'Применить выбранные строки',exact:true}).click();
 await expect(review(page).getByText('Источник изменился — обновите сравнение',{exact:true})).toBeVisible();await expect(choice).toBeChecked();
 await expect(review(page).getByRole('button',{name:'Применить выбранные строки',exact:true})).toBeDisabled();
 expect(state.applies).toHaveLength(1);expect(state.applies[0].selected_rows).toEqual(['changed','new']);expect(state.unexpected).toEqual([]);
 await bounds(page,review(page));await screenshot(page,info,'source-conflict');
});

test('click-only contextual help reflows desktop and occupies a bounded fullscreen on mobile in both themes',async({page},info)=>{
 const {state,install}=harness(page);await install();await login(page);
 const trigger=page.getByRole('button',{name:'Пояснение: Связанная финансовая таблица',exact:true});
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;document.documentElement.style.colorScheme=theme},theme);
  await trigger.hover();await trigger.focus();await page.waitForTimeout(350);
  const help=page.getByRole('dialog',{name:'Связанная финансовая таблица',exact:true});await expect(help).not.toBeVisible();
  await trigger.press('Enter');await expect(help).toBeVisible();await bounds(page,help);
  const box=await help.boundingBox();
  if(page.viewportSize().width>=1280){
   expect(box.width).toBeCloseTo(360,0);const create=await page.getByRole('button',{name:'Подключить таблицу',exact:true}).boundingBox();expect(create.x+create.width).toBeLessThanOrEqual(box.x+1);
  }else{
   expect(box.x).toBeCloseTo(0,0);expect(box.y).toBeCloseTo(0,0);expect(box.width).toBeCloseTo(page.viewportSize().width,0);
   await expect(page.locator('[data-help-scope="page"] > [inert]')).toHaveCount(1);
  }
  await screenshot(page,info,'source-help-'+theme);await page.keyboard.press('Escape');await expect(help).not.toBeVisible();await expect(trigger).toBeFocused();
 }
 expect(state.applies).toEqual([]);expect(state.unexpected).toEqual([]);
});
