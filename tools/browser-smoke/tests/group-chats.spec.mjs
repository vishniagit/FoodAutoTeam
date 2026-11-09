import {test,expect} from '@playwright/test';
import {mkdirSync,globSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const screenshots=path.join(root,'artifacts/group-chats/screenshots');
const axePath=globSync(path.join(root,'node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js'))[0];
const password='Synthetic-group-chats-preview-2026';
async function login(page,info,role='head'){
 await page.goto('/login');await page.getByLabel('Логин',{exact:true}).fill('chat-'+info.project.name+'-'+role);
 await page.getByLabel('Пароль',{exact:true}).fill(password);await page.getByRole('button',{name:'Войти',exact:true}).click();
 await expect(page.getByRole('button',{name:'Уведомления',exact:true})).toBeVisible({timeout:30000});await page.goto('/chats');
 await expect(page.getByRole('heading',{name:'Чаты',exact:true})).toBeVisible();
}
async function json(response){expect(response.ok(),await response.text()).toBe(true);return response.json()}
async function people(page){return (await json(await page.request.get('/api/v2/chats/people'))).items}
async function create(page,title){const members=await people(page);return json(await page.request.post('/api/v2/chats',{headers:{Origin:'http://127.0.0.1:3117'},data:{title,member_ids:members.filter(p=>p.roles[0]!=='analyst').map(p=>p.id),request_key:crypto.randomUUID()}}))}
async function send(page,chat,text,other={}){return json(await page.request.post('/api/v2/chats/'+chat.id+'/messages',{headers:{Origin:'http://127.0.0.1:3117'},data:{text,request_key:crypto.randomUUID(),...other}}))}
async function open(page,chat){await page.goto('/chats?chat='+chat.id);await expect(page.getByRole('heading',{name:chat.title,exact:true})).toBeVisible()}
async function action(page,message,label){await page.locator('[data-message-id="'+message.id+'"]').getByRole('button',{name:/Действия сообщения/}).click();await page.getByRole('menuitem',{name:label,exact:true}).click()}
async function geometry(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);const box=await page.getByRole('region',{name:'Выбранная рабочая группа'}).boundingBox();expect(box.x).toBeGreaterThanOrEqual(-1);expect(box.x+box.width).toBeLessThanOrEqual(page.viewportSize().width+1);if(page.viewportSize().width<=760){const nav=await page.getByRole('navigation',{name:'Мобильная навигация'}).boundingBox(),send=await page.getByRole('button',{name:'Отправить',exact:true}).boundingBox(),log=await page.getByRole('log').boundingBox();expect(send.y+send.height).toBeLessThanOrEqual(nav.y);expect(log.height).toBeGreaterThan(140)}}
async function capture(page,info,name){mkdirSync(screenshots,{recursive:true});await page.screenshot({path:path.join(screenshots,info.project.name+'-'+name+'.png'),fullPage:true})}

test('group creation, attachments and immutable task origin',async({page},info)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page,info);
 await page.getByRole('button',{name:'Новая группа',exact:true}).click();
 const groupDialog=page.getByRole('dialog',{name:'Новая рабочая группа'});
 await groupDialog.getByLabel('Название группы').fill('Рабочие материалы '+info.project.name);
 await groupDialog.getByRole('checkbox',{name:'Анна Закупки'}).check();await groupDialog.getByRole('checkbox',{name:'Мария Дизайн'}).check();
 await groupDialog.getByRole('button',{name:'Создать группу',exact:true}).click();await expect(groupDialog).toHaveCount(0);await expect(page).toHaveURL(/chat=/);
 const chatId=new URL(page.url()).searchParams.get('chat');expect(chatId).toBeTruthy();
 await page.getByRole('textbox',{name:'Сообщение в группу'}).fill('Подготовить новый макет упаковки');
 await page.getByLabel('Фото и файлы · до 5 МБ').setInputFiles({name:'requirements.txt',mimeType:'text/plain',buffer:Buffer.from('Synthetic task requirements')});
 await expect(page.getByRole('button',{name:'Убрать файл',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Отправить',exact:true}).click();
 await expect(page.getByRole('log').getByText('Подготовить новый макет упаковки',{exact:true})).toBeVisible();
 const history=await json(await page.request.get('/api/v2/chats/'+chatId+'/messages')),message=history.items.at(-1);
 await action(page,message,'Создать задачу');const dialog=page.getByRole('dialog',{name:'Задача из сообщения',exact:true});
 await dialog.getByLabel('Исполнитель').selectOption((await people(page)).find(p=>p.roles.includes('designer')).id);
 await dialog.getByLabel('Рабочая роль').selectOption('designer');
 await dialog.getByRole('button',{name:'Создать задачу',exact:true}).click();
 const taskLink=dialog.getByRole('link',{name:'Открыть задачу',exact:true});await expect(taskLink).toBeVisible();const href=await taskLink.getAttribute('href');
 await page.keyboard.press('Escape');await action(page,message,'Изменить');
 const edit=page.getByRole('dialog',{name:'Изменить сообщение'});await edit.getByLabel('Текст сообщения').fill('Исправленные требования');await edit.getByRole('button',{name:'Сохранить сообщение'}).click();await expect(edit).toHaveCount(0);
 await page.goto(href);await expect(page.getByRole('heading',{name:/Основание из чата/})).toBeVisible();
 await expect(page.getByText('Подготовить новый макет упаковки',{exact:true}).last()).toBeVisible();
 const download=await page.getByRole('link',{name:'requirements.txt',exact:true}).getAttribute('href');expect((await page.request.get(download)).ok()).toBe(true);
 await page.goto('/chats?chat='+chatId);await geometry(page);await capture(page,info,'thread');expect(errors).toEqual([]);
});

test('live replies, personal unread and membership revocation',async({page,browser},info)=>{
 await login(page,info);const chat=await create(page,'Живое обсуждение '+info.project.name);await open(page,chat);
 const other=await browser.newContext({baseURL:'http://127.0.0.1:3117',viewport:page.viewportSize()});
 try{
  const buyer=await other.newPage();await login(buyer,info,'buyer');const initial=await send(buyer,chat,'Сообщение от закупок');
  await expect(page.getByRole('log').getByText('Сообщение от закупок',{exact:true})).toBeVisible();
  await action(page,initial,'Ответить');await page.getByRole('textbox',{name:'Сообщение в группу'}).fill('Принято, проверю');await page.getByRole('button',{name:'Отправить',exact:true}).click();
  await expect.poll(async()=>(await json(await buyer.request.get('/api/v2/chats/summary'))).unread_count).toBeGreaterThan(0);
  await open(buyer,chat);await expect(buyer.getByRole('log').getByText('Принято, проверю',{exact:true})).toBeVisible();
  await expect.poll(async()=>(await json(await buyer.request.get('/api/v2/chats/'+chat.id))).unread_count).toBe(0);
  await action(buyer,initial,'Создать задачу');
  await expect(buyer.getByRole('dialog',{name:'Задача из сообщения',exact:true})).toBeVisible();
  const detail=await json(await page.request.get('/api/v2/chats/'+chat.id));
  await json(await page.request.patch('/api/v2/chats/'+chat.id,{headers:{Origin:'http://127.0.0.1:3117'},data:{version:detail.version,title:detail.title,owner_id:detail.owner_id,archived:false,member_ids:detail.members.filter(p=>!p.roles.includes('buyer')).map(p=>p.id)}}));
  await expect(buyer.getByText('Доступ к группе изменился. Переписка и её файлы закрыты.')).toBeVisible({timeout:12000});
  await expect(buyer.getByRole('dialog',{name:'Задача из сообщения',exact:true})).toHaveCount(0);
  expect((await buyer.request.get('/api/v2/chats/'+chat.id+'/messages')).status()).toBe(404);
  expect(await buyer.getByRole('log').count()).toBe(0);
 }finally{await other.close()}
});

test('draft survives navigation, search opens history and themes fit viewport',async({page},info)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page,info);const chat=await create(page,'История и черновик '+info.project.name);
 const anchor=await send(page,chat,'Найти старые требования по упаковке');await open(page,chat);
 await page.getByRole('textbox',{name:'Сообщение в группу'}).fill('Неотправленный черновик');
 await page.goto('/chats');await open(page,chat);await expect(page.getByRole('textbox',{name:'Сообщение в группу'})).toHaveValue('Неотправленный черновик');await geometry(page);
 await page.addScriptTag({path:axePath});let result=await page.evaluate(()=>window.axe.run('main',{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}));expect(result.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)}))).toEqual([]);
 await page.evaluate(()=>{localStorage.setItem('fat-theme','dark');document.documentElement.setAttribute('data-theme','dark');window.dispatchEvent(new Event('fat-theme-change'))});await page.waitForTimeout(350);await geometry(page);await capture(page,info,'dark');
 result=await page.evaluate(()=>window.axe.run('main',{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}}));expect(result.violations.map(v=>v.id)).toEqual([]);
 if(info.project.name.startsWith('mobile'))await page.getByRole('link',{name:'← Группы',exact:true}).click();
 await page.getByRole('button',{name:'Сообщения',exact:true}).click();await page.getByRole('searchbox',{name:'Поиск чатов и сообщений'}).fill('старые требования');
 await page.locator('a[href*="message='+anchor.id+'"]').click();await expect(page.locator('[data-message-id="'+anchor.id+'"][data-focus=true]')).toBeVisible();
 await expect(page.getByRole('textbox',{name:'Сообщение в группу'})).toHaveValue('Неотправленный черновик');expect(errors).toEqual([]);
});
