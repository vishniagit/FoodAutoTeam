import {test,expect} from '@playwright/test';
const sku={id:'photo-sku',code:'PHOTO-01',name:'Тестовый товар',version:1,status:'active'};
async function setup(page,selected=true){
 const writes=[];
 await page.route('**/api/**',route=>{const request=route.request(),path=new URL(request.url()).pathname;
  if(request.method()!=='GET'){
   if(path!=='/api/design/assets'||request.method()!=='POST')throw Error('Unexpected write '+path);
   writes.push(request.postDataJSON());return route.fulfill({json:{id:'new-photo',width:600,height:600}});
  }
  return route.fulfill({json:path==='/api/me'?{roles:['head'],permissions:['design.read','design.write','catalog.read'],role_names:{head:'Руководитель'},demo:false}:path.startsWith('/api/catalog-options/')?sku:path==='/api/catalog-page'?{items:Array.from({length:12},(_,i)=>({...sku,id:sku.id+i,code:sku.code+'-'+i})),has_more:false,next_cursor:null}:{items:[],has_more:false,next_cursor:null}});
 });
 await page.goto(selected?'/products/editor?designSku='+sku.id:'/products/editor');
 await page.getByRole('button',{name:'Выбрать фото и открыть PhotoCraft вручную',exact:true}).click();
 if(selected)await expect(page.getByRole('region',{name:'Товар для фото'}).getByText(sku.name,{exact:true})).toBeVisible();
 return writes;
}
async function fixture(page){return Buffer.from(await page.evaluate(()=>{const c=document.createElement('canvas');c.width=600;c.height=600;const ctx=c.getContext('2d');ctx.fillStyle='#7856d9';ctx.fillRect(0,0,600,600);return c.toDataURL().split(',')[1];}),'base64');}
test('actual PhotoCraft opens, edits and exports an image for explicit asset saving',async({page},info)=>{
 test.skip(info.project.name==='mobile','The native desktop editor export menu is exercised on desktop; the mobile container is checked separately.');test.setTimeout(90000);
 const writes=await setup(page),errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.getByLabel('Загрузить исходное фото',{exact:true}).setInputFiles({name:'product.png',mimeType:'image/png',buffer:await fixture(page)});await expect(page.getByAltText('Выбранное исходное фото')).toBeVisible();await page.getByRole('button',{name:'Открыть в PhotoCraft',exact:true}).click();
 const editor=page.frameLocator('iframe[title="PhotoCraft — редактор изображения"]');await expect(editor.locator('#photocraft_loading')).toHaveCount(0,{timeout:60000});await expect(page.getByText('Редактор готов',{exact:true})).toBeVisible();await expect(page.getByText(/Фото передано в редактор/)).toBeVisible();
 // Native egui controls render in canvas. Wait until the dropped document is drawn.
 await expect.poll(()=>page.evaluate(()=>document.querySelector('iframe')?.contentWindow?.document?.title)).toBe('PhotoCraft');
 await expect(page.getByRole('slider',{name:'Положение рабочей области'})).toHaveCount(0);const box=await editor.locator('canvas').boundingBox();expect(box.width).toBeGreaterThanOrEqual(1200);expect(box.height).toBeGreaterThanOrEqual(800);await page.screenshot({path:info.outputPath('full-workspace.png')});
 await page.waitForTimeout(1200);const canvas=editor.locator('canvas');
 await canvas.click({position:{x:500,y:350}});await canvas.click({position:{x:58,y:14}});await canvas.hover({position:{x:150,y:386}});await page.waitForTimeout(350);await canvas.click({position:{x:390,y:386}});
 const preview=page.getByAltText('Результат редактирования');await expect(preview).toBeVisible({timeout:15000});
 const dark=await preview.evaluate(image=>{const c=document.createElement('canvas');c.width=image.naturalWidth;c.height=image.naturalHeight;const ctx=c.getContext('2d');ctx.drawImage(image,0,0);const pixels=ctx.getImageData(0,0,c.width,c.height).data;let n=0;for(let i=0;i<pixels.length;i+=4)if(pixels[i]<32&&pixels[i+1]<32&&pixels[i+2]<32&&pixels[i+3]>240)n++;return n;});expect(dark).toBeGreaterThan(20);
 expect(writes).toHaveLength(0);await page.getByLabel('Права на изображение',{exact:true}).fill('Собственная тестовая фотография');await page.getByRole('button',{name:'Сохранить новую версию',exact:true}).click();await expect(page.getByRole('button',{name:'Сохранено',exact:true})).toBeVisible();expect(writes).toHaveLength(1);expect(writes[0]).toMatchObject({sku_id:sku.id,rights:'Собственная тестовая фотография'});expect(writes[0].png).toMatch(/^data:image\/png;base64,/);expect(errors).toEqual([]);
});
test('photo workspace keeps source and result controls inside the viewport',async({page})=>{
 await setup(page);await expect(page.getByText('Здесь появится ваше фото',{exact:true})).toBeVisible();await expect(page.getByLabel('Загрузить исходное фото',{exact:true})).toBeEnabled();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 const response=await page.request.get('/vendor/photocraft/index.html');expect(response.status()).toBe(200);expect(response.headers()['x-frame-options']).toBe('SAMEORIGIN');expect(response.headers()['content-security-policy']).toContain("frame-ancestors 'self'");
 const main=await page.request.get('/products/editor');expect(main.headers()['content-security-policy']).toContain("frame-ancestors 'none'");expect(main.headers()['content-security-policy']).not.toContain('wasm-unsafe-eval');
});

test('selects the product in a bounded searchable dialog',async({page})=>{
 await setup(page,false);await page.getByRole('button',{name:'Выбрать товар',exact:true}).click();const first=page.getByRole('button',{name:'Выбрать PHOTO-01-0 · Тестовый товар',exact:true});await expect(first).toBeVisible();const dialog=page.getByRole('dialog',{name:'Выберите товар',exact:true});const viewport=page.viewportSize();expect((await dialog.boundingBox()).width).toBeLessThanOrEqual(viewport.width);await expect(page.getByRole('textbox',{name:'Поиск товара'})).toBeVisible();await first.click();await expect(dialog).toHaveCount(0);await expect(page.getByRole('region',{name:'Товар для фото'}).getByText('PHOTO-01-0',{exact:true})).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('editing uses the viewport and toggling panels preserves the live document',async({page},info)=>{
 test.setTimeout(90000);await setup(page);await page.getByLabel('Загрузить исходное фото',{exact:true}).setInputFiles({name:'product.png',mimeType:'image/png',buffer:await fixture(page)});await expect(page.getByAltText('Выбранное исходное фото')).toBeVisible();await page.getByRole('button',{name:'Открыть в PhotoCraft',exact:true}).click();const dialog=page.getByRole('dialog',{name:'Редактор изображения · PhotoCraft'});await expect(dialog).toBeVisible();const box=await dialog.boundingBox(),size=page.viewportSize();expect(box.x).toBe(0);expect(box.y).toBe(0);expect(box.width).toBe(size.width);expect(box.height).toBe(size.height);const editor=page.frameLocator('iframe[title="PhotoCraft — редактор изображения"]');await expect(page.getByText('Редактор готов',{exact:true})).toBeAttached({timeout:60000});await expect(editor.locator('#photocraft_loading')).toHaveCount(0,{timeout:60000});await page.evaluate(()=>{document.querySelector('iframe').contentWindow.__workspaceMarker='keep';});await page.getByRole('button',{name:'Результат',exact:true}).click();await expect(page.getByRole('complementary',{name:'Результат и сохранение'})).toBeVisible();await page.getByRole('button',{name:'Закрыть боковую панель'}).click();await expect(page.getByRole('complementary',{name:'Результат и сохранение'})).toHaveCount(0);expect(await page.evaluate(()=>document.querySelector('iframe').contentWindow.__workspaceMarker)).toBe('keep');
 if(info.project.name==='mobile'){const slider=page.getByRole('slider',{name:'Положение рабочей области'});await expect(slider).toBeVisible();await slider.fill('100');expect(await page.locator('iframe').evaluate(frame=>frame.parentElement.scrollLeft)).toBeGreaterThan(500);await expect(page.getByRole('button',{name:'Результат',exact:true})).toBeVisible();}
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:info.outputPath('editing-viewport.png')});
});

test('previews a library image before opening the editor',async({page},info)=>{await setup(page);const image=await fixture(page);await page.route('**/api/design/assets-page?*',route=>route.fulfill({json:{items:[{id:'a-1',sku_id:sku.id,name:'Фото товара',image_url:'/api/design/assets/a-1/image',width:600,height:600}],has_more:false,next_cursor:null}}));await page.route('**/api/design/assets/a-1/image',route=>route.fulfill({contentType:'image/png',body:image}));await page.getByRole('button',{name:'Обновить библиотеку'}).click();await page.getByRole('button',{name:'Выбрать фото: Фото товара',exact:true}).click();await expect(page.getByAltText('Выбранное исходное фото')).toBeVisible();await expect(page.locator('iframe')).toHaveCount(0);await expect(page.getByRole('button',{name:'Открыть в PhotoCraft',exact:true})).toBeEnabled();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:info.outputPath('source-photo-page.png'),fullPage:true});});
