// Filled forms, conflicts, keyboard geometry and chats against the owned synthetic preview only.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),packages=fs.readdirSync(path.join(root,'node_modules/.pnpm'));
const pkg=name=>path.join(root,'node_modules/.pnpm',packages.find(p=>p.startsWith(name+'@')),'node_modules',name);
process.env.LD_LIBRARY_PATH=[path.join(root,'.tools/browser-libs/root/usr/lib/x86_64-linux-gnu'),path.join(root,'.tools/browser-libs/root/lib/x86_64-linux-gnu'),process.env.LD_LIBRARY_PATH].filter(Boolean).join(':');
process.env.FONTCONFIG_FILE=path.join(root,'.tools/browser-libs/fonts.conf');process.env.PLAYWRIGHT_BROWSERS_PATH=path.join(root,'.tools/browsers');process.env.PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS='1';
const engines=require(pkg('playwright-core')),engine=process.env.BROWSER??'chromium',base='http://127.0.0.1:3131';
const directory=path.join(root,'artifacts/visual-audit-20261109/implementation',process.env.RUN_LABEL??('flows-'+engine));fs.mkdirSync(directory,{recursive:true});
const {pageOverflow}=require('./page-overflow.cjs');
const check=async page=>{const g=await page.evaluate(pageOverflow);assert(g.S<=g.W+1,JSON.stringify(g));assert.deepEqual(g.out,[]);await page.addScriptTag({path:path.join(pkg('axe-core'),'axe.min.js')});const errors=await page.evaluate(async()=>{const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}});return r.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)}))});assert.deepEqual(errors,[])};
(async()=>{
 const browser=await engines[engine].launch(engine==='chromium'?{executablePath:path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome'),args:['--no-sandbox','--disable-dev-shm-usage']}:{});
 const page=await browser.newPage({viewport:{width:390,height:844},locale:'ru-RU',reducedMotion:'reduce'}),results=[];
 const record=async(name,run)=>{if(process.env.FLOW_CASES&&!new RegExp(process.env.FLOW_CASES).test(name))return;try{await run();results.push({name,passed:true})}catch(error){results.push({name,passed:false,error:error.message});await page.screenshot({path:path.join(directory,name+'.png'),fullPage:true}).catch(()=>{})}fs.writeFileSync(path.join(directory,'results.json'),JSON.stringify(results,null,2))};
 try{
  const login=await page.request.post(base+'/api/auth/local/login',{headers:{Origin:base},data:{login:'visual-admin',password:'Synthetic-visual-standard-2026'}});assert(login.ok());
  for(const width of [320,390,768,1440])await record('task-conflict-'+width,async()=>{
   await page.setViewportSize({width,height:width<500?844:1000});await page.goto(base+'/tasks');
   const opener=page.getByRole('button',{name:'Создать задачу',exact:true});await opener.click();const dialog=page.getByRole('dialog',{name:'Новая задача',exact:true});await dialog.waitFor();
   await dialog.getByRole('button',{name:'Создать',exact:true}).click();await dialog.getByRole('alert').first().waitFor();
   const title='Сверить длинное название товара и комплектацию перед изменением себестоимости';await dialog.getByLabel('Название',{exact:true}).fill(title);await dialog.getByLabel('Исполнитель по роли').selectOption('buyer');
   await page.route('**/api/tasks',route=>route.request().method()==='POST'?route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({detail:'Синтетический конфликт версии'})}):route.continue());
   await dialog.getByRole('button',{name:'Создать',exact:true}).click();await dialog.getByText(/Запись изменилась или операция конфликтует/).waitFor();assert.equal(await dialog.getByLabel('Название',{exact:true}).inputValue(),title);
   await dialog.locator('[data-context-help]').first().click();await page.getByRole('button',{name:'Закрыть пояснение',exact:true}).waitFor();assert.equal(await dialog.getByLabel('Название',{exact:true}).inputValue(),title);await check(page);await page.keyboard.press('Escape');await page.getByRole('button',{name:'Закрыть пояснение',exact:true}).waitFor({state:'hidden'});assert(await dialog.isVisible());
   await dialog.locator('[data-ui=dialog-body]').evaluate(e=>e.scrollTop=e.scrollHeight);const close=await dialog.getByRole('button',{name:'Закрыть',exact:true}).boundingBox();assert(close.y>=0&&close.y+close.height<=page.viewportSize().height);await check(page);
   await page.screenshot({path:path.join(directory,'task-'+width+'.png'),fullPage:false});
   page.once('dialog',d=>d.dismiss());await page.keyboard.press('Escape');assert(await dialog.isVisible());assert.equal(await dialog.getByLabel('Название',{exact:true}).inputValue(),title);
   page.once('dialog',d=>d.accept());await page.keyboard.press('Escape');await dialog.waitFor({state:'hidden'});assert(await opener.evaluate(e=>document.activeElement===e));await page.unroute('**/api/tasks');
  });
  await record('search-short-screen',async()=>{
   await page.setViewportSize({width:1024,height:568});await page.goto(base+'/');await page.getByRole('button',{name:'Поиск Ctrl K',exact:true}).click();const dialog=page.getByRole('dialog');await dialog.waitFor();
   await dialog.locator('[data-ui=dialog-body]').evaluate(e=>e.scrollTop=e.scrollHeight);const title=await dialog.locator('[data-ui=dialog-title]').boundingBox(),close=await dialog.getByRole('button',{name:'Закрыть',exact:true}).boundingBox();assert(title.y>=0&&close.y>=0);
   for(let n=0;n<30;n++){await page.keyboard.press('Tab');assert(await dialog.evaluate(e=>e.contains(document.activeElement)))}await check(page);await page.keyboard.press('Escape');await dialog.waitFor({state:'hidden'});
  });
  const people=await (await page.request.get(base+'/api/v2/chats/people')).json();
  const create=await page.request.post(base+'/api/v2/chats',{headers:{Origin:base},data:{title:'Учебная группа проверки интерфейса',member_ids:people.items.map(p=>p.id),request_key:crypto.randomUUID()}});assert(create.ok(),await create.text());const chat=await create.json();
  for(let n=0;n<12;n++){const r=await page.request.post(base+'/api/v2/chats/'+chat.id+'/messages',{headers:{Origin:base},data:{text:'Сообщение '+n+' — обсуждаем длинное название товара, его комплектацию и задачу по обновлению документа.',request_key:crypto.randomUUID()}});assert(r.ok())}
  for(const width of [320,390,820,1440])await record('filled-chat-'+width,async()=>{
   await page.setViewportSize({width,height:width<500?844:1000});await page.goto(base+'/chats?chat='+chat.id);await page.getByRole('log').waitFor();const draft='Неотправленный черновик для проверки сохранения';await page.getByRole('textbox',{name:'Сообщение в группу'}).fill(draft);await check(page);
   const navigation=page.getByRole('navigation',{name:'Мобильная навигация'});const nav=await navigation.isVisible()?await navigation.boundingBox():null,send=await page.getByRole('button',{name:'Отправить',exact:true}).boundingBox();if(nav)assert(send.y+send.height<=nav.y+1);
   if(width<500){await page.evaluate(()=>{Object.defineProperty(window.visualViewport,'height',{configurable:true,get:()=>480});window.visualViewport.dispatchEvent(new Event('resize'))});await page.waitForTimeout(100);const nav2=await page.getByRole('navigation',{name:'Мобильная навигация'}).boundingBox(),send2=await page.getByRole('button',{name:'Отправить',exact:true}).boundingBox();assert(send2.y+send2.height<=nav2.y+1);assert(send2.y+send2.height<=480);await page.screenshot({path:path.join(directory,'chat-keyboard-'+width+'.png')});await page.evaluate(()=>{delete window.visualViewport.height;window.visualViewport.dispatchEvent(new Event('resize'))})}
   await page.goto(base+'/chats');await page.goto(base+'/chats?chat='+chat.id);await page.getByRole('log').waitFor();assert.equal(await page.getByRole('textbox',{name:'Сообщение в группу'}).inputValue(),draft);
  });
  await record('readonly-permissions',async()=>{
   const context=await browser.newContext({viewport:{width:390,height:844},locale:'ru-RU'});
   try{const response=await context.request.post(base+'/api/auth/demo',{headers:{Origin:base},data:{role:'viewer'}});assert(response.ok());const readonly=await context.newPage();await readonly.goto(base+'/tasks');await readonly.getByRole('heading',{level:1}).waitFor();assert.equal(await readonly.getByRole('button',{name:'Создать задачу',exact:true}).count(),0);await check(readonly);
    const forbidden=await context.request.post(base+'/api/tasks',{headers:{Origin:base},data:{title:'Запись запрещена наблюдателю',role:'buyer',priority:'normal',due_days:2}});assert.equal(forbidden.status(),403);
   }finally{await context.close()}
  });
  await record('slow-load-and-error',async()=>{
   let delayed=true;await page.route('**/api/v2/products?*',async route=>{if(delayed){await new Promise(r=>setTimeout(r,8500));delayed=false}return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Учебная временная ошибка источника'})})});
   await page.setViewportSize({width:390,height:844});await page.goto(base+'/products');await page.getByText(/данные ещё загружаются/).first().waitFor({timeout:12000});await page.getByRole('heading',{name:'Не удалось выполнить действие'}).first().waitFor({timeout:20000});await check(page);await page.unroute('**/api/v2/products?*');
  });
  const failed=results.filter(r=>!r.passed);console.log(JSON.stringify({browser:engine,cases:results.length,passed:results.length-failed.length,failed}));if(failed.length)process.exitCode=1;
 }finally{await browser.close()}
})().catch(error=>{console.error(error.stack);process.exitCode=1});
