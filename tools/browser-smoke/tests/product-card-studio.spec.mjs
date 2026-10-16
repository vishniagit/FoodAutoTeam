import {test,expect} from '@playwright/test';
test('creates and edits a product card while preserving the saved original',async({page})=>{
 const calls=[],errors=[];page.on('pageerror',error=>errors.push(error.message));
 const sku={id:'card-sku',name:'Гранола миндальная',code:'GR-001',version:4,status:'active'};
 const projects=[];const pixel=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aL1sAAAAASUVORK5CYII=','base64');
 await page.route('**/api/**',route=>{const req=route.request(),p=new URL(req.url()).pathname;
  if(p.endsWith('/image'))return route.fulfill({contentType:'image/png',body:pixel});
  if(req.method()!=='GET'){
   if(p.endsWith('/brief'))return route.fulfill({json:{prompt:'Карточка товара: '+sku.name,warnings:[],reference_count:0,mode:'create',variants:1}});
   if(!p.endsWith('/generate'))throw Error('Unexpected write '+p);
   const body=req.postDataJSON();calls.push(body);const project={id:'project-'+calls.length,title:'Карточка '+calls.length,version:1,status:'draft',result_asset_id:'result-'+calls.length,image_url:'/api/design/assets/result-'+calls.length+'/image',deliverable:'product_card',card_kind:body.card_kind};projects.unshift(project);return route.fulfill({json:{projects:[project],reused:false}});
  }
  const data=p==='/api/me'?{roles:['head'],permissions:['tasks.read','design.read','design.write','catalog.read'],role_names:{head:'Руководитель'},demo:false}:p==='/api/catalog-page'?{items:[sku],has_more:false,next_cursor:null,as_of:'2026-10-15'}:p.startsWith('/api/catalog-options/')?sku:p.endsWith('/status')?{configured:true,codex_available:false}:p.endsWith('/history')?{items:projects,has_more:false,next_offset:null}:{items:[],has_more:false,next_cursor:null};return route.fulfill({json:data});
 });
 await page.goto('/products/cards');await expect(page.getByRole('heading',{name:'ИИ-карточки товара',exact:true})).toBeVisible();
 await page.getByRole('button',{name:/^Выбрать GR-001/}).click();
 await page.getByRole('group',{name:'Формат карточки'}).getByRole('button',{name:/Инфографика/}).click();
 await page.getByRole('textbox',{name:'Надписи на карточке',exact:true}).fill('Хрустящий завтрак');
 await page.getByRole('button',{name:'Подготовить бриф',exact:true}).click();await expect(page.getByText('Карточка товара: '+sku.name,{exact:true})).toBeVisible();
 const generate=page.getByRole('button',{name:/Создать и сохранить вариант карточки/});await generate.click();await expect(page.getByRole('heading',{name:'Карточка 1',exact:true})).toBeVisible();
 expect(calls[0]).toMatchObject({deliverable:'product_card',card_kind:'features',front_text:'Хрустящий завтрак'});
 await page.getByRole('button',{name:'Доработать этот вариант',exact:true}).click();await expect(generate).toBeDisabled();
 await page.getByRole('textbox',{name:'Что создать или изменить',exact:true}).fill('Сделай фон светлее и сохрани товар');await generate.click();await expect(page.getByRole('heading',{name:'Карточка 2',exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Карточка 1',exact:true})).toBeVisible();expect(calls[1]).toMatchObject({mode:'refine',deliverable:'product_card',source_asset_ids:['result-1']});
 await page.reload();await expect(page.getByRole('heading',{name:'Карточка 1',exact:true})).toBeVisible();await expect(page.getByRole('heading',{name:'Карточка 2',exact:true})).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect(errors).toEqual([]);
});
