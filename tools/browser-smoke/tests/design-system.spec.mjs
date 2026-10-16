import {test,expect} from '@playwright/test';

test('shared controls retain one design across workspace and portal scopes',async({page})=>{
 await page.route('**/api/**',route=>route.fulfill({json:new URL(route.request().url()).pathname==='/api/me'?{roles:['head'],permissions:['tasks.read'],role_names:{head:'Руководитель'},demo:false}:{items:[],closed:false,more:false,closed_days:30,buckets:{overdue:0,today:0,week:0,later:0},roles:[],sources:[]}}));
 await page.goto('/tasks');await expect(page.getByRole('heading',{name:'Задачи команды',exact:true})).toBeVisible();
 const design=await page.evaluate(async()=>{
  await document.fonts.ready;
  const root=getComputedStyle(document.querySelector('.fat-shell'));
  const rows=[];
  for(const scope of ['fat','shell','adaptive-dialog','modal','fat fat-dialog']){
   const host=document.createElement('div');host.className=scope;host.style.cssText='position:relative;inset:auto;transform:none';
   host.innerHTML='<button type="button" class="fat-button fat-button-primary">Сохранить</button><button type="button" class="fat-button fat-button-secondary">Отмена</button><button type="button" class="fat-icon-button" aria-label="Закрыть"><span>×</span></button>';
   document.body.append(host);const styles=Array.from(host.querySelectorAll('button'),el=>{const s=getComputedStyle(el);return {background:s.backgroundColor,radius:s.borderRadius,minHeight:s.minHeight,font:s.fontFamily};});rows.push({scope,styles});host.remove();
  }
  return {rows,brand:root.getPropertyValue('--ds-brand').trim(),font:root.fontFamily,nav:getComputedStyle(document.querySelector('.fat-sidebar')).backgroundColor};
 });
 expect(design.brand).toBe('#6255d9');expect(design.nav).toBe('rgb(21, 29, 48)');
 for(const row of design.rows){expect(row.styles[0].background,row.scope).toBe('rgb(98, 85, 217)');expect(row.styles[0].radius,row.scope).toBe('11px');expect(row.styles[1].background,row.scope).toBe('rgb(255, 255, 255)');expect(row.styles[2].radius,row.scope).toBe('11px');expect(parseFloat(row.styles[0].minHeight)).toBeGreaterThanOrEqual(page.viewportSize().width<=800?44:40);expect(row.styles[0].font).toBe(design.font);}
 const search=page.getByRole('button',{name:'Поиск Ctrl K',exact:true});await search.focus();expect(await search.evaluate(el=>getComputedStyle(el).outlineStyle)).toBe('solid');
});

test('design text and action colours maintain readable contrast',async({page})=>{
 await page.goto('/login');
 const colours=await page.evaluate(()=>{const s=getComputedStyle(document.documentElement);return Object.fromEntries(['text','muted','brand','danger','success','warning'].map(key=>[key,s.getPropertyValue('--ds-'+key).trim()]));});
 const luminance=hex=>{const v=hex.replace('#','').match(/../g).map(value=>parseInt(value,16)/255).map(value=>value<=.04045?value/12.92:((value+.055)/1.055)**2.4);return .2126*v[0]+.7152*v[1]+.0722*v[2];};
 for(const [name,hex] of Object.entries(colours)){expect(1.05/(luminance(hex)+.05),name).toBeGreaterThanOrEqual(4.5);}
});
