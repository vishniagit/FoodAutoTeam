// All invitations and task changes are synthetic; no production password is used.
import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import overflow from '../../ui-check/page-overflow.cjs';
import overlap from '../../ui-check/card-overlap.cjs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..'),shots=path.join(root,'artifacts/ui-shots/team-automation-20261022');mkdirSync(shots,{recursive:true});
test.beforeEach(async({page})=>{
 page.forbiddenWrites=[];page.executionErrors=[];
 page.on('pageerror',()=>page.executionErrors.push('pageerror'));
 await page.route('**/api/**',route=>{
  if(!['GET','HEAD','OPTIONS'].includes(route.request().method())&&!new URL(route.request().url()).pathname.endsWith('/auth/demo')){
   page.forbiddenWrites.push(new URL(route.request().url()).pathname);return route.abort();
  }
  return route.continue();
 });
});
test.afterEach(async({page})=>{expect(page.forbiddenWrites).toEqual([]);expect(page.executionErrors).toEqual([])});
async function login(page){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForURL('**/');}
async function probe(page,info,name){
 const geometry=await page.evaluate(overflow.pageOverflow);expect(geometry.S).toBeLessThanOrEqual(geometry.W+1);expect(geometry.out).toEqual([]);
 expect((await page.evaluate(overlap.cardOverlap)).issues).toEqual([]);
 await page.addScriptTag({path:path.join(root,'node_modules/.pnpm/axe-core@4.13.0/node_modules/axe-core/axe.min.js')});
 expect(await page.evaluate(async()=>(await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})))).toEqual([]);
 await page.screenshot({path:path.join(shots,info.project.name+'-'+name+'.png'),fullPage:true,mask:[page.locator('[data-sensitive]')]});
}
test('home points to team setup when nobody can receive tasks',async({page},info)=>{
 await page.route('**/api/v2/me/day',route=>route.fulfill({json:{tasks:[],signals:[],decisions:[],approvals:[],kpis:[],integrations:[],generated_at:'2026-10-22T14:00:00Z',team_setup:{eligible_people:0,unassigned:60,has_profile:false}}}));
 await page.route('**/api/v2/tasks?**',route=>new URL(route.request().url()).searchParams.get('scope')==='mine'?route.fulfill({json:{items:[],total:0}}):route.continue());
 await login(page);await expect(page.getByRole('link',{name:'Настроить команду и роли'})).toBeVisible();await expect(page.getByText(/Задачи не назначены: добавьте команду/)).toBeVisible();await probe(page,info,'home');
});
test('owner wizard retains roles, creates a synthetic invitation and rotates it with versions',async({page},info)=>{
 let hasProfile=false,member=null,writes=[];
 const roleRows=[['admin','Администратор'],['buyer','Закупщик'],['finance','Финансист']].map(([key,name])=>({key,name,changes:[],sees:[],approves:false,people:[],open:0,free:0}));
 await page.route('**/api/me',async route=>{const response=await route.fetch();const user=await response.json();await route.fulfill({json:{...user,id:'local:synthetic-owner',demo:false,roles:['admin'],role_names:{...user.role_names,admin:'Администратор',buyer:'Закупщик'}}})});
 await page.route('**/api/v2/team/people',route=>route.fulfill({json:{items:[],roles:roleRows,uncovered:['buyer'],active:0,can:{write:true}}}));
 await page.route('**/api/v2/team/setup**',async route=>{
  const request=route.request(),url=new URL(request.url()),suffix=url.pathname.replace('/api/v2/team/setup','');
  if(request.method()==='GET')return route.fulfill({json:{can_invite:true,has_profile:hasProfile,eligible_people:hasProfile?1:0,unassigned:hasProfile?0:4,roles:roleRows,queues:[{role:'buyer',name:'Закупщик',count:hasProfile?0:4,owners:hasProfile?1:0}],items:member?[member]:[]}});
  const body=request.postDataJSON();writes.push({suffix,body});
  if(suffix==='/self'){expect(body.roles).toEqual(['admin','buyer']);hasProfile=true;return route.fulfill({json:{assigned:4}})}
  if(suffix==='/members'){expect(body.roles).toEqual(['buyer']);member={id:'synthetic-member',version:1,account_version:2,name:body.name,login:body.login,roles:body.roles,active:true,personal:true,pending:true,eligible:false};return route.fulfill({json:{...member,setup_path:'/login#setup=synthetic-invitation-one&login='+body.login,expires_at:'2026-10-25T14:00:00Z'}})}
  if(suffix.endsWith('/invitation')){expect(body).toEqual({version:1,account_version:2});member={...member,version:2,account_version:3};return route.fulfill({json:{...member,setup_path:'/login#setup=synthetic-invitation-two&login='+member.login,expires_at:'2026-10-25T14:00:00Z'}})}
  throw new Error('Unexpected synthetic team action');
 });
 await login(page);await page.goto('/team/people?setup=1');
 await page.getByLabel('Ваше имя',{exact:true}).fill('Synthetic owner');await page.getByRole('checkbox',{name:'Закупщик',exact:true}).check();await expect(page.getByRole('checkbox',{name:'Администратор',exact:true})).toBeDisabled();
 await probe(page,info,'self-profile');await page.getByRole('button',{name:'Добавить профиль и назначить задачи',exact:true}).click();await expect(page.getByText('Рабочий профиль добавлен. Назначено задач: 4.')).toBeVisible();
 await page.getByLabel('Имя сотрудника',{exact:true}).fill('Synthetic buyer with a long display name');await page.getByLabel('Логин сотрудника',{exact:true}).fill('synthetic.buyer');await page.getByRole('checkbox',{name:'Закупщик',exact:true}).check();await probe(page,info,'invite-form');
 await page.getByRole('button',{name:'Создать приглашение',exact:true}).click();await expect(page.getByLabel('Ссылка установки пароля')).toHaveValue(/synthetic-invitation-one/);await probe(page,info,'invitation');
 await page.getByText('Входы сотрудников · 1',{exact:true}).click();await page.getByRole('button',{name:'Новая ссылка',exact:true}).click();await expect(page.getByLabel('Ссылка установки пароля')).toHaveValue(/synthetic-invitation-two/);expect(writes).toHaveLength(3);
});
test('aggregate task searches all 89 source rows and paginates the visible cards',async({page},info)=>{
 await login(page);const response=await page.request.get('/api/v2/tasks?scope=team&limit=1');const data=await response.json();const id=data.items[0].id;
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/v2/tasks/'+id,async route=>{const response=await route.fetch(),data=await response.json();return route.fulfill({json:{...data,title:'Разобрать падение продаж за неделю',signal_group:{title:'Причины падения продаж',week:'2026-10-19',items:Array.from({length:89},(_,i)=>({ref:'synthetic-'+i,label:'Synthetic product '+i+' · '+(i===88?'price increased':'stock out'),href:'/sales/signals',observed:i!==0}))}}})});
 await page.goto('/tasks/'+id);await expect(page.getByRole('region',{name:'Состав сводной задачи'})).toBeVisible();const group=page.getByRole('region',{name:'Состав сводной задачи'});
 await expect(group.locator('[data-ui=record-card]')).toHaveCount(15);await probe(page,info,'group');await group.getByRole('button',{name:'Показать ещё 15',exact:true}).click();await expect(group.locator('[data-ui=record-card]')).toHaveCount(30);
 await group.getByLabel('Поиск в сводной задаче').fill('price increased');await expect(group.locator('[data-ui=record-card]')).toHaveCount(1);await expect(group.getByText('Synthetic product 88 · price increased')).toBeVisible();expect(errors).toEqual([]);
});
test('invited login name is shown while the setup fragment is removed',async({page},info)=>{
 await page.route('**/api/health',route=>route.fulfill({json:{demo:false}}));
 await page.goto('/login#setup=synthetic-setup-for-member&login=synthetic.buyer');await expect(page.getByLabel('Новый пароль',{exact:true})).toBeVisible();await expect(page.getByText(/Логин: synthetic.buyer/)).toBeVisible();expect(page.url()).not.toContain('synthetic-setup');await probe(page,info,'member-setup');
});
