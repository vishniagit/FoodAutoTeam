import {test,expect} from '@playwright/test';
import {globSync,mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const screenshots=path.join(root,'artifacts/notifications/screenshots');
const axePath=globSync(path.join(root,'node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js'))[0];
const password='Synthetic-notifications-preview-2026';
const drawer=page=>page.getByRole('dialog',{name:'Уведомления',exact:true});
const cards=page=>drawer(page).locator('[data-ui=notification-card]');
const summary=async page=>{const response=await page.request.get('/api/notifications/inbox/summary');expect(response.ok()).toBe(true);return response.json()};

async function login(page,info,scenario,person='a'){
 await page.goto('/login');
 await page.getByLabel('Логин',{exact:true}).fill('notify-'+info.project.name+'-'+scenario+'-'+person);
 await page.getByLabel('Пароль',{exact:true}).fill(password);
 await page.getByRole('button',{name:'Войти',exact:true}).click();
 await expect(page.getByRole('button',{name:'Уведомления',exact:true})).toBeVisible();
}
async function open(page){await page.getByRole('button',{name:'Уведомления',exact:true}).click();await expect(drawer(page)).toBeVisible()}
async function geometry(page){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 const box=await drawer(page).boundingBox(),viewport=page.viewportSize();
 expect(box.x).toBeGreaterThanOrEqual(-1);expect(box.y).toBeGreaterThanOrEqual(-1);
 expect(box.x+box.width).toBeLessThanOrEqual(viewport.width+1);
 expect(box.y+box.height).toBeLessThanOrEqual(viewport.height+1);
 if(viewport.width<=800)expect(Math.abs(box.width-viewport.width)).toBeLessThanOrEqual(1);
}
async function accessible(page){
 // Contrast must be measured after the 200 ms drawer/theme transition.
 // Whole-document animation promises include paused, scroll-driven timelines.
 await page.waitForTimeout(350);
 await geometry(page);
 if(!axePath)throw new Error('axe-core is required for notification accessibility acceptance');
 await page.addScriptTag({path:axePath});
 const result=await page.evaluate(()=>window.axe.run('[role=dialog]',{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}));
 expect(result.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)}))).toEqual([]);
}
async function capture(page,info,name){mkdirSync(screenshots,{recursive:true});await page.screenshot({path:path.join(screenshots,info.project.name+'-'+name+'.png'),fullPage:true})}
async function badgeAccessible(page){
 await page.addScriptTag({path:axePath});await page.waitForTimeout(350);
 const result=await page.getByRole('button',{name:'Уведомления',exact:true}).evaluate(element=>window.axe.run(element,{runOnly:{type:'rule',values:['color-contrast']}}));
 expect(result.violations.map(item=>item.id)).toEqual([]);
}

test('rich cards, exact destinations, filters and both themes',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await login(page,info,'cards');expect((await summary(page)).unread_count).toBe(31);
 await expect(page.locator('[data-ui=notification-badge]')).toHaveText('31');await badgeAccessible(page);
 await open(page);await expect(cards(page)).toHaveCount(25);
 const first=drawer(page).locator('[data-notification-id="notify-'+info.project.name+'-cards-task-0-notice"]');
 await expect(first).toContainText('остатки набора');await expect(first).toContainText('3');
 await expect(first.getByRole('link').first()).toHaveAttribute('href','/tasks/notify-'+info.project.name+'-cards-task-0');
 await accessible(page);await capture(page,info,'cards-light');
 await page.evaluate(()=>{localStorage.setItem('fat-theme','dark');document.documentElement.setAttribute('data-theme','dark');window.dispatchEvent(new Event('fat-theme-change'))});
 await accessible(page);await capture(page,info,'cards-dark');
 await drawer(page).getByRole('button',{name:'Согласования',exact:true}).click();await expect(cards(page)).toHaveCount(1);
 await expect(cards(page).first().getByRole('link').first()).toHaveAttribute('href','/tasks/approvals?id=notify-'+info.project.name+'-cards-approval');
 await drawer(page).getByRole('button',{name:'События',exact:true}).click();await expect(cards(page)).toHaveCount(1);
 await expect(cards(page).first()).toContainText('Ежедневная сводка');
 await drawer(page).getByRole('button',{name:'Задачи',exact:true}).click();await expect(cards(page)).toHaveCount(25);
 const unreadTab=drawer(page).getByRole('tab',{name:'Непрочитанные',exact:true});await unreadTab.focus();await page.keyboard.press('ArrowRight');
 await expect(drawer(page).getByRole('tab',{name:'Все',exact:true})).toHaveAttribute('aria-selected','true');
 await page.keyboard.press('Home');await expect(unreadTab).toHaveAttribute('aria-selected','true');
 await page.keyboard.press('Escape');await expect(drawer(page)).toHaveCount(0);await badgeAccessible(page);
 expect(errors).toEqual([]);
});

test('read state is personal, persists after reload and leaves the shared role untouched',async({page,browser},info)=>{
 await login(page,info,'read');await open(page);await expect(cards(page)).toHaveCount(25);
 const id='notify-'+info.project.name+'-read-task-0-notice';
 const first=drawer(page).locator('[data-notification-id="'+id+'"]');
 await first.getByRole('button',{name:/^Отметить прочитанным:/}).click();
 await expect.poll(async()=>(await summary(page)).unread_count).toBe(30);
 await expect(drawer(page).locator('[data-notification-id="'+id+'"]')).toHaveCount(0);
 const other=await browser.newContext({baseURL:'http://127.0.0.1:3115',viewport:page.viewportSize()});
 try{
  const colleague=await other.newPage();await login(colleague,info,'read','b');
  expect((await summary(colleague)).unread_count).toBe(31);
  const legacy=await colleague.request.get('/api/notifications');
  expect((await legacy.json()).find(item=>item.id===id).read_at).toBeNull();
 }finally{await other.close()}
 await page.reload();expect((await summary(page)).unread_count).toBe(30);
 await open(page);await expect(drawer(page).locator('[data-notification-id="'+id+'"]')).toHaveCount(0);
});

test('closing preserves unread state; card navigation opens the exact task and reads it',async({page},info)=>{
 await login(page,info,'navigate');const before=(await summary(page)).unread_count;
 await page.goto('/?notifications=open');await expect(drawer(page)).toBeVisible();await expect(cards(page)).toHaveCount(25);
 await page.keyboard.press('Escape');await expect(drawer(page)).toHaveCount(0);
 expect(new URL(page.url()).searchParams.has('notifications')).toBe(false);
 expect((await summary(page)).unread_count).toBe(before);
 const bell=page.getByRole('button',{name:'Уведомления',exact:true});
 await open(page);await page.keyboard.press('Escape');await expect(drawer(page)).toHaveCount(0);await expect(bell).toBeFocused();
 await open(page);const id='notify-'+info.project.name+'-navigate-task-0';
 const heading=drawer(page).locator('[data-notification-id="'+id+'-notice"]').getByRole('heading');
 await heading.scrollIntoViewIfNeeded();const area=await heading.boundingBox();expect(area).not.toBeNull();
 // A stretched link intentionally receives pointer events above the heading.
 await page.mouse.click(area.x+area.width/2,area.y+area.height/2);
 await expect(page).toHaveURL(new RegExp('/tasks/'+id+'$'));await expect(drawer(page)).toHaveCount(0);
 await expect.poll(async()=>(await summary(page)).unread_count).toBe(before-1);
});

test('all pages keep accurate totals and bulk reading affects only the observed records',async({page},info)=>{
 await login(page,info,'bulk');expect((await summary(page)).unread_count).toBe(31);
 await open(page);await expect(cards(page)).toHaveCount(25);
 await drawer(page).getByRole('button',{name:/Показать ещё|Загрузить ещё/}).click();await expect(cards(page)).toHaveCount(31);
 expect((await summary(page)).unread_count).toBe(31);
 await drawer(page).getByRole('button',{name:'Прочитать показанные',exact:true}).click();
 await expect.poll(async()=>(await summary(page)).unread_count).toBe(0);await expect(cards(page)).toHaveCount(0);
 await accessible(page);await capture(page,info,'empty');
 await drawer(page).getByRole('tab',{name:/^Все/}).click();await expect(cards(page)).toHaveCount(25);
 await expect(drawer(page).getByRole('button',{name:/^Отметить прочитанным:/})).toHaveCount(0);
 await accessible(page);await capture(page,info,'history');
});

test('failed feed can retry and reduced motion keeps a usable drawer',async({page},info)=>{
 await page.emulateMedia({reducedMotion:'reduce'});await login(page,info,'error');let fail=true;
 await page.route('**/api/notifications/inbox?*',route=>fail?route.fulfill({status:503,json:{detail:'Учебная временная ошибка ленты'}}):route.continue());
 await open(page);await expect(drawer(page).getByRole('button',{name:'Повторить',exact:true})).toBeVisible({timeout:15000});
 await accessible(page);await capture(page,info,'error');fail=false;
 await drawer(page).getByRole('button',{name:'Повторить',exact:true}).click();await expect(cards(page)).toHaveCount(25);
 await geometry(page);
 await page.route('**/api/notifications/inbox/read',route=>route.fulfill({status:503,json:{detail:'Учебная ошибка отметки прочтения'}}));
 const id='notify-'+info.project.name+'-error-task-0';
 await drawer(page).locator('[data-notification-id="'+id+'-notice"]').getByRole('link').first().click();
 await expect(page).toHaveURL(new RegExp('/tasks/'+id+'$'));
 expect((await summary(page)).unread_count).toBe(31);
 await open(page);await expect(drawer(page).locator('[data-notification-id="'+id+'-notice"]')).toBeVisible();
 await expect(drawer(page)).toContainText('Учебная ошибка отметки прочтения');
});
