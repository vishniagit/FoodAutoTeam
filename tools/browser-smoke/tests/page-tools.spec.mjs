import {test,expect} from '@playwright/test';

test('page menus remain usable on short and narrow screens',async({page})=>{
 const writes=[],errors=[];
 page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/api/**',route=>{
  const request=route.request(),path=new URL(request.url()).pathname;
  if(request.method()!=='GET'){writes.push(path);return route.abort();}
  const data=path==='/api/me'?{roles:['head'],permissions:['catalog.read'],role_names:{head:'Руководитель'},demo:false}:path==='/api/v2/products'?{items:[],total:0}:path==='/api/v2/products/attention'?{total:0,kinds:[]}:{items:[],has_more:false,next_cursor:null};
  return route.fulfill({json:data});
 });
 await page.setViewportSize({width:568,height:320});
 await page.goto('/products');
 await expect(page.getByRole('heading',{name:'Товары',exact:true})).toBeVisible();
 const help=page.getByText('Как работать',{exact:true}),view=page.getByText('Вид',{exact:true});
 const openPanel=page.locator('details[open] [data-page-popover]');
 const fits=async()=>{
  await expect.poll(()=>openPanel.evaluate(element=>{
   const rect=element.getBoundingClientRect();
   return rect.left>=15&&rect.right<=innerWidth-15&&rect.bottom<=innerHeight-15;
  })).toBe(true);
 };
 await help.click();await fits();
 expect(await openPanel.evaluate(element=>element.scrollHeight>element.clientHeight)).toBe(true);
 await openPanel.evaluate(element=>element.scrollTop=element.scrollHeight);
 await expect(openPanel.locator('li').last()).toBeInViewport();
 await help.press('Escape');await expect(help).toBeFocused();await expect(openPanel).toHaveCount(0);
 await view.click();await fits();
 await page.getByRole('button',{name:/Компактный/}).click();
 await expect(page.locator('.fat-shell')).toHaveAttribute('data-density','compact');
 await page.setViewportSize({width:320,height:568});await fits();
 await page.mouse.click(4,200);await expect(openPanel).toHaveCount(0);
 expect(errors).toEqual([]);expect(writes).toEqual([]);
});
