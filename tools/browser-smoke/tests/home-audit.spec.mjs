import {test,expect} from '@playwright/test';

async function login(page,role='head'){
 await page.goto('/login');await page.getByRole('combobox',{name:'Роль',exact:true}).selectOption(role);await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{level:1,name:/^Сегодня, /})).toBeVisible();
}
async function geometry(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true)}

test('home uses the API date and keeps the thirty closed days when opening sales',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const dayResponse=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v2/me/day'&&r.ok());
 const metricsResponse=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v2/me/metrics'&&r.ok());
 await login(page);const day=await (await dayResponse).json(),report=await (await metricsResponse).json();
 const date=new Date(day.generated_at).toLocaleDateString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'long'});
 await expect(page.getByRole('heading',{level:1,name:'Сегодня, '+date,exact:true})).toBeVisible();
 expect((Date.parse(report.until)-Date.parse(report.since))/86400000).toBe(29);
 const yesterday=new Date(new Date(day.generated_at).getTime()-86400000).toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});expect(report.until).toBe(yesterday);
 const metrics=page.getByRole('region',{name:'Показатели за 30 дней',exact:true}),link=metrics.getByRole('link',{name:'Выручка',exact:true});
 await expect(link).toHaveAttribute('href','/sales?from='+report.since+'&to='+report.until);
 if(report.revenue?.value==null)await expect(link.locator('xpath=ancestor::article').locator('strong')).toHaveText('—');
 await geometry(page);await link.click();await expect(page.getByRole('heading',{level:1,name:'Продажи',exact:true})).toBeVisible();
 expect(new URL(page.url()).searchParams.get('from')).toBe(report.since);expect(new URL(page.url()).searchParams.get('to')).toBe(report.until);expect(errors).toEqual([]);
});

test('home shows five nearest personal tasks and the full queue count',async({page})=>{
 await page.route('**/api/v2/tasks?*',route=>{
  const query=new URL(route.request().url()).searchParams;
  if(query.get('scope')!=='mine'||query.get('limit')!=='5')return route.continue();
  return route.fulfill({json:{items:Array.from({length:5},(_,i)=>({id:'home-task-'+i,title:'Ближайшая задача '+(i+1),due_at:'2026-11-15T10:00:00Z',status:'open',source:'manual'})),total:12}});
 });
 await login(page);const queue=page.locator('[data-ui=today-tasks]');
 await expect(queue.getByRole('heading',{name:'Мои задачи · 12',exact:true})).toBeVisible();await expect(queue.getByRole('listitem')).toHaveCount(5);
 await expect(queue.getByRole('link',{name:'Все задачи',exact:true})).toHaveAttribute('href','/tasks?scope=mine');
 await page.reload();await expect(queue.getByRole('listitem')).toHaveCount(5);await geometry(page);
});

test('buyer home does not fetch or display financial metrics',async({page})=>{
 const finance=[];page.on('request',r=>{if(new URL(r.url()).pathname.startsWith('/api/v2/finance/'))finance.push(r.url())});
 await login(page,'buyer');const me=await page.request.get('/api/me');expect((await me.json()).permissions).not.toContain('finance.read');
 await expect(page.getByRole('region',{name:'Показатели за 30 дней',exact:true})).toBeVisible();
 await expect(page.getByRole('link',{name:'Маржа',exact:true})).toHaveCount(0);await geometry(page);expect(finance).toEqual([]);
});

test('failed metrics stay unknown and retry restores the period without losing the task queue',async({page})=>{
 let fail=true;
 const report={since:'2026-10-05',until:'2026-11-03',revenue:{value:'1000.99',complete:false,daily:[]},stock:{previous:null,daily:[]},margin:{value:null,known:null,complete:false,daily:[],gaps:[]}};
 await page.route('**/api/v2/me/metrics?*',route=>route.fulfill(fail?{status:503,json:{detail:'Синтетический сбой источника'}}:{json:report}));
 await login(page);const failure=page.getByText('Не удалось обновить показатели.',{exact:false});await expect(failure).toBeVisible({timeout:15000});
 const revenue=page.getByRole('region',{name:'Показатели за 30 дней',exact:true}).getByRole('link',{name:'Выручка',exact:true});await expect(revenue.locator('xpath=ancestor::article').locator('strong')).toHaveText('—');
 await expect(page.locator('[data-ui=today-tasks]')).toBeVisible();fail=false;await page.getByRole('button',{name:'Повторить',exact:true}).click();
 await expect(failure).toHaveCount(0);await expect(revenue).toHaveAttribute('href','/sales?from='+report.since+'&to='+report.until);await expect(revenue.locator('xpath=ancestor::article').locator('strong')).not.toHaveText('—');await geometry(page);
});
