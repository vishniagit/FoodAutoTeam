import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Readiness} from '../features/products/Readiness';
import {Ads} from '../features/sales/Ads';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/sales/ads',useSearchParams:()=>new URLSearchParams()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'test',tenant_id:'test',roles:['head'],permissions:['catalog.read','sales.read','finance.read']})}));
vi.mock('../features/products/ProductGuide',()=>({ProductGuide:()=>null}));
vi.mock('recharts',()=>({ResponsiveContainer:()=>null,BarChart:()=>null,Bar:()=>null,XAxis:()=>null,YAxis:()=>null,Tooltip:()=>null,CartesianGrid:()=>null,ReferenceLine:()=>null}));
const items=Array.from({length:41},(_,i)=>({sku_id:'test-'+i,id:'test-'+i,name:'Проверочный товар '+i,code:'TEST-'+i,photo_url:null,content_ready:false,checks:[{key:'specs',ok:false,note:'Нет спецификации',href:'/products/quality'}],done:0,total:1,nm_ids:['test-'+i],spend:'1000',spend_before:'900',views:100,clicks:10,ctr:'10',cpc:'100',orders:1,cpo:'1000',ads_revenue:'2000',revenue:'2000',drr:'50',campaigns:[]}));
const client=()=>new QueryClient({defaultOptions:{queries:{retry:false}}});
beforeEach(()=>{
 vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
 vi.mocked(api).mockImplementation(async path=>path==='/v2/products/readiness'?{items,checks:[{key:'specs',label:'Спецификация',missing:41}],ready:0}:{since:'2026-10-01',until:'2026-10-07',enabled:true,updated_at:null,error:null,next_request_at:null,items,campaigns:Array.from({length:20},(_,i)=>({id:'campaign-'+i,spend:'1000',spend_before:'900',views:100,clicks:10,orders:1,ads_revenue:'2000',products:1,cpo:'1000',drr_ads:'50',last_day:null})),days:[{day:'2026-10-01',spend:'1000',orders:1}],summary:{spend:'41000',spend_before:'40000',revenue:'82000',drr:'50',orders:41,campaigns:20},limitation:'Тестовые данные'});
});
it('readiness searches all products beyond the first mobile batch and resets after filtering',async()=>{
 const view=render(<QueryClientProvider client={client()}><Readiness/></QueryClientProvider>);
 await screen.findByText('Показано: 15 из 41');
 expect(view.container.querySelectorAll('[data-ui="record-card"]')).toHaveLength(15);
 fireEvent.click(screen.getByRole('button',{name:'Показать ещё 15'}));
 expect(screen.getByText('Показано: 30 из 41')).toBeTruthy();
 fireEvent.change(screen.getByRole('searchbox',{name:'Поиск товара'}),{target:{value:'TEST-40'}});
 expect(await screen.findByText('Показано: 1 из 41')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Проверочный товар 40'})).toBeTruthy();
 expect(screen.queryByRole('button',{name:/Показать ещё/})).toBeNull();
 fireEvent.change(screen.getByRole('searchbox',{name:'Поиск товара'}),{target:{value:''}});
 await waitFor(()=>expect(screen.getByText('Показано: 15 из 41')).toBeTruthy());
});
it('ad product and campaign batches reset when changing the view while totals stay complete',async()=>{
 const view=render(<QueryClientProvider client={client()}><Ads/></QueryClientProvider>);
 await screen.findByText('Показано: 15 из 41');
 expect(view.container.querySelectorAll('[data-ui="record-card"]')).toHaveLength(15);
 expect(screen.getByRole('button',{name:'По товарам · 41'})).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Показать ещё 15'}));
 expect(screen.getByText('Показано: 30 из 41')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'По кампаниям · 20'}));
 expect(screen.getByText('Показано: 15 из 20')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Показать ещё 5'}));
 expect(screen.getByText('Показано: 20 из 20')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'По товарам · 41'}));
 expect(screen.getByText('Показано: 15 из 41')).toBeTruthy();
});
it('readiness pages long desktop lists by 30',async()=>{
 vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
 const view=render(<QueryClientProvider client={client()}><Readiness/></QueryClientProvider>);
 await screen.findByText('Показано: 30 из 41');
 expect(view.container.querySelectorAll('[data-ui="record-card"]')).toHaveLength(30);
 fireEvent.click(screen.getByRole('button',{name:'Показать ещё 11'}));
 expect(screen.getByText('Показано: 41 из 41')).toBeTruthy();
});
for(const [name,component] of [['ads',<Ads key="ads"/>]] as const){
 it(name+' keeps all records on desktop',async()=>{
  vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  const view=render(<QueryClientProvider client={client()}>{component}</QueryClientProvider>);
  await screen.findByText('Показано: 41 из 41');
  expect(view.container.querySelectorAll('[data-ui="record-card"]')).toHaveLength(41);
  expect(screen.queryByRole('button',{name:/Показать ещё/})).toBeNull();
 });
}
