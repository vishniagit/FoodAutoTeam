import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import overflow from '../../ui-check/page-overflow.cjs';
import overlap from '../../ui-check/card-overlap.cjs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..'),shots=path.join(root,'artifacts/ui-shots/brand-images-20261023');mkdirSync(shots,{recursive:true});
const sku={id:'brand-fixture',code:'SLIM-TEAM-FIXTURE',name:'Печенье SlimTeam с длинным названием для проверки карточки',version:2,status:'active'};
const svg='<svg xmlns="http://www.w3.org/2000/svg" width="600" height="800"><rect width="600" height="800" fill="#ece8df"/><rect x="110" y="250" width="380" height="450" rx="20" fill="#6b452f"/><text x="300" y="120" text-anchor="middle" font-family="sans-serif" font-size="40" fill="#433023">Source card fixture</text><text x="300" y="460" text-anchor="middle" font-family="sans-serif" font-size="42" fill="white">SLIM TEAM</text></svg>',photo='data:image/svg+xml,'+encodeURIComponent(svg);
const asset={id:'base-fixture',sku_id:sku.id,name:'Базовая карточка SlimTeam',image_url:'/api/design/assets/base-fixture/image',width:600,height:800};
const project={id:'result-fixture',title:'Карточка SlimTeam',result_asset_id:'result-fixture',image_url:'/api/design/assets/result-fixture/image',version:1,status:'draft',deliverable:'product_card',card_kind:'hero'};
test.beforeEach(async({page})=>{
 page.forbiddenWrites=[];page.executionErrors=[];page.imageRequests=[];page.importFailures=0;
 page.on('pageerror',()=>page.executionErrors.push('pageerror'));
 await page.route('**/api/**',route=>{if(!['GET','HEAD','OPTIONS'].includes(route.request().method())&&!new URL(route.request().url()).pathname.endsWith('/auth/demo')){page.forbiddenWrites.push(new URL(route.request().url()).pathname);return route.abort();}return route.continue();});
 await page.route('**/api/me',async route=>{const response=await route.fetch(),user=await response.json();return route.fulfill({json:{...user,id:'local:synthetic-owner',demo:false,roles:['admin']}});});
 await page.route('**/api/catalog-options/brand-fixture',route=>route.fulfill({json:sku}));
 await page.route('**/api/design/assets/*/image',route=>route.fulfill({contentType:'image/svg+xml',body:svg}));
 await page.route('**/api/design/assets-page?**',route=>route.fulfill({json:{items:[],has_more:false,next_cursor:null}}));
 await page.route('**/api/design/packaging-ai/**',route=>{
  const url=new URL(route.request().url()),suffix=url.pathname.replace('/api/design/packaging-ai','');
  if(suffix==='/status')return route.fulfill({json:{configured:false,codex_available:true,codex_autorun:true}});
  if(suffix==='/base-card'){
   if(route.request().method()==='GET')return route.fulfill({json:{brand_supported:true,available:true,photo_url:photo}});
   expect(route.request().postDataJSON()).toEqual({sku_id:sku.id,sku_version:sku.version});
   if(page.importFailures-->0)return route.fulfill({status:502,json:{detail:'Базовая карточка временно недоступна. Повторите загрузку.'}});
   return route.fulfill({json:asset});
  }
  if(suffix==='/codex/requests'&&route.request().method()==='POST'){
   const body=route.request().postDataJSON();page.imageRequests.push(body);
   expect(body.keep_brand_logo).toBe(true);expect(body.source_asset_ids).toEqual(['base-fixture']);expect(body.instructions).toContain('логотип SLIM TEAM');
   return route.fulfill({json:{request_id:'job-fixture',status:'waiting_for_codex',projects:[],run:{state:'running'}}});
  }
  if(suffix==='/codex/requests/job-fixture')return route.fulfill({json:{request_id:'job-fixture',status:'completed',projects:[project],run:{state:'done'}}});
  if(suffix==='/codex/requests'||suffix==='/history')return route.fulfill({json:{items:[],has_more:false,next_offset:null}});
  throw Error('Unexpected synthetic image route '+suffix);
 });
});
test.afterEach(async({page})=>{expect(page.forbiddenWrites).toEqual([]);expect(page.executionErrors).toEqual([])});
async function login(page){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForURL('**/');}
async function probe(page,info,name){
 const geometry=await page.evaluate(overflow.pageOverflow);expect(geometry.S).toBeLessThanOrEqual(geometry.W+1);expect(geometry.out).toEqual([]);
 expect((await page.evaluate(overlap.cardOverlap)).issues).toEqual([]);
 await page.addScriptTag({path:path.join(root,'node_modules/.pnpm/axe-core@4.13.0/node_modules/axe-core/axe.min.js')});
 expect(await page.evaluate(async()=>(await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})))).toEqual([]);
 await page.screenshot({path:path.join(shots,info.project.name+'-'+name+'.png'),fullPage:true});
}
for(const route of ['/products/cards','/products/editor'])test('personal image workflow '+route,async({page},info)=>{
 await login(page);await page.goto(route+'?designSku='+sku.id);
 await page.getByRole('button',{name:'Шаблон SlimTeam: Главная карточка',exact:true}).click();
 const launch=page.getByRole('button',{name:route.endsWith('/cards')?'Создать карточку':'Создать изображение',exact:true});
 await expect(launch).toBeDisabled();expect(page.imageRequests).toHaveLength(0);
 await probe(page,info,route.endsWith('/cards')?'cards-preset':'editor-preset');
 await page.getByRole('button',{name:'Добавить базовую карточку',exact:true}).click();await expect(launch).toBeEnabled();
 await probe(page,info,route.endsWith('/cards')?'cards-reference':'editor-reference');
 await launch.click();await expect(page.getByRole('img',{name:route.endsWith('/cards')?'Карточка SlimTeam':'Изображение, созданное по промпту',exact:true})).toBeVisible();
 expect(page.imageRequests).toHaveLength(1);await probe(page,info,route.endsWith('/cards')?'cards-result':'editor-result');
});
test('base photo import error can be retried without launching generation',async({page},info)=>{
 page.importFailures=1;await login(page);await page.goto('/products/cards?designSku='+sku.id);
 await page.getByRole('button',{name:'Шаблон SlimTeam: Инфографика',exact:true}).click();await page.getByRole('button',{name:'Добавить базовую карточку',exact:true}).click();
 await expect(page.getByText('Базовая карточка временно недоступна. Повторите загрузку.',{exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'Создать карточку',exact:true})).toBeDisabled();await probe(page,info,'import-error');
 await page.getByRole('button',{name:'Добавить базовую карточку',exact:true}).click();await expect(page.getByRole('button',{name:'Создать карточку',exact:true})).toBeEnabled();expect(page.imageRequests).toHaveLength(0);
});
