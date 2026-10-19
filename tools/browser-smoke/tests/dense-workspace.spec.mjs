import {test,expect} from '@playwright/test';
import {writeFileSync,readdirSync,readFileSync,existsSync} from 'node:fs';
import path from 'node:path';

const baseline=process.env.DENSE_VISUAL_BASELINE==='1';
const sourceRoot=path.resolve(process.env.DENSE_RELEASE_ROOT||'.');
const products=Array.from({length:25},(_,i)=>({id:'dense-'+i,name:'Гранола с миндалём '+String(i+1).padStart(2,'0'),
 code:'GR-'+String(i+1).padStart(3,'0'),photo_url:null,units:120+i,stock:420,days_stock:'28',revenue:'42000',
 channels:{wb:{sales_complete:true},ozon:{sales_complete:true}},attention:[]}));
async function login(page){
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.locator('.fat-shell')).toBeVisible();
 await page.route('**/api/v2/products?*',route=>route.fulfill({json:{items:products,total:25}}));
 await page.route('**/api/v2/products/attention*',route=>route.fulfill({json:{total:0,kinds:[]}}));
 const deals=Array.from({length:12},(_,i)=>({id:'deal-'+i,title:'Поставка гранолы '+(i+1),customer_id:'buyer',customer:'Завтраки и кофе',amount:'125000.00',stage:'proposal',stage_name:'Предложение',next:'negotiation',next_name:'Переговоры',expected_on:'2026-12-10',late:false,owner_role:'marketplace_manager',owner_name:'Менеджер',assignee_id:null,assignee:'Анна Иванова',loss_reason:'',can:true,history:[{id:'step-'+i,kind:'call',kind_name:'Звонок',text:'Согласовать объём и дату поставки',at:'2026-10-19T12:00:00Z',who:'Анна Иванова',task:{id:'task-'+i,open:true,due:'2026-12-01'}}],open_steps:1,version:1}));
 await page.route('**/api/v2/sales/clients',route=>route.fulfill({json:{deals,customers:[{id:'buyer',name:'Завтраки и кофе',company:'ООО Завтраки',email:'buyer@example.test',phone:'',source:'manual',note:'',active:true,deals:12,open_amount:'1500000.00',won_amount:'0',version:1}],summary:{open:12,open_amount:'1500000.00',late:0,won_amount:'0'},owners:[{key:'marketplace_manager',name:'Менеджер'}],today:'2026-10-19',can:{write:true}}}));
 const orders=Array.from({length:12},(_,i)=>({id:'order-'+i,version:1,status:'approved',stage:'Согласован',late:false,sku_id:'sku',sku_name:'Гранола с миндалём',sku_code:'GR-001',supplier_id:'factory',supplier_name:'Пищевое производство',quantity:500,accepted:0,defective:0,outstanding:500,expected_on:'2026-12-10',created_on:'2026-10-19',approved:true,note:'',next:'Поставщик готовит заказ',actions:['ship','reschedule','cancel'],unit_cost:'80.00',total:'40000.00',receipts:[],tasks:[]}));
 await page.route('**/api/v2/supply/orders',route=>route.fulfill({json:{items:orders,statuses:[{key:'approved',label:'Согласованы',count:12}],late:0,open_sum:'480000.00',today:'2026-10-19',filter:{supplier:null,sku:null},can:{create:true,write:true,approve:true,cost:true}}}));
}
async function settled(page){
 await expect(page.locator('main').getByRole('heading').first()).toBeVisible({timeout:20000});
 await page.evaluate(()=>document.fonts.ready);
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
}
test('representative screens and populated catalogue',async({page},info)=>{
 const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 page.on('request',r=>{if(r.url().includes('/api/')&&!['GET','HEAD'].includes(r.method()))writes.push(r.method()+' '+new URL(r.url()).pathname)});
 const routes=['/','/products','/tasks?layout=board','/sales/clients','/operations/autopilot','/supply/orders','/finance/expenses','/products/development','/team/people','/settings'].filter(route=>existsSync(path.join(sourceRoot,'apps/web/app/(workspace)',route.split('?')[0],'page.tsx')));
 const metrics=[];
 for(const route of routes){
  await page.goto(route);await settled(page);
  if(route==='/products'){
   if(!baseline)await expect(page.getByRole('button',{name:'Таблица',exact:true})).toHaveAttribute('aria-pressed','true');
   await expect(page.getByRole('link',{name:new RegExp('^'+products[0].name)}).first()).toBeVisible();
   if(!baseline&&info.project.name==='laptop'){
    const visible=await page.locator('.fat-table tbody tr').evaluateAll(rows=>rows.filter(row=>row.getBoundingClientRect().bottom<=innerHeight).length);
    expect(visible).toBeGreaterThanOrEqual(8);
   }
  }
  if(!baseline)await expect(page.locator('.fat-shell')).toHaveAttribute('data-density','compact');
  metrics.push({route,...await page.evaluate(()=>({height:document.documentElement.scrollHeight,width:innerWidth}))});
  await page.screenshot({path:info.outputPath((baseline?'before':'after')+'-'+route.replace(/[^a-zA-Z0-9]+/g,'-')+'.png'),fullPage:true});
 }
 writeFileSync(info.outputPath('measurements.json'),JSON.stringify(metrics,null,2));
 expect(errors).toEqual([]);expect(writes).toEqual([]);
});

test('density persists, explicit catalogue views and portalled forms',async({page},info)=>{
 test.skip(baseline,'Baseline captures only.');
 await login(page);await page.goto('/products?view=tiles&period=7&q=granola');await settled(page);
 await expect(page.getByRole('button',{name:'Карточки',exact:true})).toHaveAttribute('aria-pressed','true');
 await page.getByText('Вид',{exact:true}).click();await page.getByRole('button',{name:/Просторный/}).click();
 await expect(page.locator('.fat-shell')).toHaveAttribute('data-density','comfortable');
 await page.reload();await settled(page);await expect(page.locator('.fat-shell')).toHaveAttribute('data-density','comfortable');
 await expect(page.getByRole('button',{name:'Карточки',exact:true})).toHaveAttribute('aria-pressed','true');
 await page.goto('/sales/clients');await settled(page);await page.getByRole('button',{name:'Новый клиент',exact:true}).click();
 const dialog=page.getByRole('dialog');await expect(dialog).toHaveAttribute('data-density','comfortable');
 const field=dialog.getByRole('textbox',{name:'Имя или название',exact:true});
 expect(await field.evaluate(el=>el.getBoundingClientRect().height)).toBeGreaterThanOrEqual(info.project.name==='mobile'?44:40);
 await page.keyboard.press('Escape');await expect(dialog).toHaveCount(0);
 await page.getByText('Вид',{exact:true}).click();await page.getByRole('button',{name:/Компактный/}).click();
 await page.mouse.click(4,200);await page.getByRole('button',{name:'Новый клиент',exact:true}).click();
 await expect(dialog).toHaveAttribute('data-density','compact');
 expect(await field.evaluate(el=>el.getBoundingClientRect().height)).toBeGreaterThanOrEqual(info.project.name==='mobile'?44:32);
 await page.keyboard.press('Escape');
 await page.goto('/products');await settled(page);
 const last=page.locator('.fat-table tbody tr').last();await last.scrollIntoViewIfNeeded();
 const menu=last.locator('summary');await menu.click();
 const links=last.locator('nav');await expect(links).toBeVisible();
 expect(await links.evaluate(el=>{const r=el.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})).toBe(true);
 await menu.press('Escape');await expect(menu).toBeFocused();await expect(links).toBeHidden();
 await page.setViewportSize({width:320,height:568});await settled(page);
 await page.getByText('Вид',{exact:true}).click();
 const popover=page.locator('details[open] [data-page-popover]');await expect(popover).toBeVisible();
 expect(await popover.evaluate(el=>{const r=el.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight})).toBe(true);
});

test('all static workspace routes retain their layout',async({page},info)=>{
 test.skip(baseline||info.project.name==='tablet'||info.project.name==='desktop','Full route pass on laptop and mobile.');
 test.setTimeout(300000);await login(page);const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const root=path.join(sourceRoot,'apps/web/app/(workspace)'),routes=[];
 function walk(dir){for(const entry of readdirSync(dir,{withFileTypes:true})){
  if(entry.isDirectory()&&!entry.name.includes('['))walk(path.join(dir,entry.name));
  else if(entry.name==='page.tsx')routes.push('/'+path.relative(root,dir).split(path.sep).join('/'));
 }}walk(root);
 for(const route of routes){await page.goto(route);await settled(page);}
 writeFileSync(info.outputPath('routes.json'),JSON.stringify(routes,null,2));expect(errors).toEqual([]);
});

test('retained tools and existing product tabs retain their layout',async({page},info)=>{
 test.skip(baseline||!['laptop','mobile'].includes(info.project.name),'Retained route pass on laptop and mobile.');
 test.setTimeout(300000);await login(page);const errors=[],writes=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(r.url().includes('/api/')&&!['GET','HEAD'].includes(r.method()))writes.push(r.method()+' '+new URL(r.url()).pathname)});
 const source=readFileSync(path.join(sourceRoot,'apps/web/lib/retainedTools.ts'),'utf8');
 const tools=JSON.parse(source.match(/export const retainedTools:[^=]+=(\[[\s\S]*?\n\]);/)[1]).filter(t=>t.retained);
 const routes=tools.map(t=>t.href);
 const response=await page.request.get('/api/v2/products?limit=1');expect(response.ok()).toBe(true);
 const sku=(await response.json()).items[0].id;
 const root=path.join(sourceRoot,'apps/web/app/(workspace)/products/[sku]');
 routes.push('/products/'+sku,...readdirSync(root,{withFileTypes:true}).filter(e=>e.isDirectory()).map(e=>'/products/'+sku+'/'+e.name));
 const tasks=await page.request.get('/api/v2/tasks?limit=1');const task=(await tasks.json()).items[0];
 if(task)routes.push('/tasks/'+task.id);
 for(const route of routes){await page.goto(route);await settled(page);if(route.startsWith('/tools/'))await expect(page.locator('[data-ui=retained-tool],.fat-error-state').first()).toBeVisible();}
 writeFileSync(info.outputPath('retained-and-object-routes.json'),JSON.stringify(routes,null,2));expect(errors).toEqual([]);expect(writes).toEqual([]);
});
