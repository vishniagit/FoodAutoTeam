import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Sales} from '../features/sales/Sales';
import {Prices} from '../features/sales/Prices';
import {Finance} from '../features/finance/Finance';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/finance',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:[],permissions:['finance.read','sales.read']})}));
vi.mock('../ui/PeriodPicker',()=>({usePeriod:()=>'&since=2026-10-01&until=2026-10-22',PeriodPicker:()=>null}));
vi.mock('../features/finance/FinanceAnalytics',()=>({FinanceAnalytics:()=>null}));
vi.mock('../features/finance/UnitAnalytics',()=>({UnitAnalytics:()=>null}));
vi.mock('../features/sales/SalesAnalytics',()=>({SalesAnalytics:()=>null}));
vi.mock('recharts',()=>({ResponsiveContainer:()=>null,BarChart:()=>null,Bar:()=>null,XAxis:()=>null,YAxis:()=>null,Tooltip:()=>null,CartesianGrid:()=>null,ReferenceLine:()=>null}));
const products=Array.from({length:41},(_,i)=>({id:'synthetic-'+i,name:'Товар '+i,code:'TEST-'+i,photo_url:null,linked:true,provider:'wb',providers:['wb'],units:1,units_before:1,revenue:String(1000-i),previous_revenue:'900',returns:0,channels:{},fees:'-10',payout:'100',fees_complete:true,cost:'20',version:1,cogs:'20',profit:'80',margin:80,recent:true,seller_price:'120',previous_price:'110',price_change:9,buyer_price:'115',marketplace_discount:4,payout_share:83,includes_logistics:true,current_price:'120'}));
const totals={revenue:'41000',returns_amount:'0',net:'41000',units:41,returns:0,average:'1000'};
beforeEach(()=>{
 localStorage.clear();
 vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
 vi.mocked(api).mockImplementation(async path=>path.startsWith('/v2/sales/prices')?{since:'2026-10-01',until:'2026-10-22',before_since:'2026-09-01',items:products}:path.startsWith('/v2/sales/overview')?{since:'2026-10-01',until:'2026-10-22',previous:{since:'2026-09-01',until:'2026-09-22'},providers:[],products,daily:[],total:{current:totals,previous:totals},complete:true,previous_complete:true,updated_at:null}:{since:'2026-10-01',until:'2026-10-22',providers:[],products,gaps:[],groups:[],total:{revenue:'41000',fees:'-410',payout:'40590',cogs:'820',cost_coverage:'100',profit:'39770',profit_known:'39770',complete:true}});
});
for(const [name,component] of [['sales',<Sales key="sales"/>],['finance',<Finance key="finance"/>],['unit',<Prices key="unit" mode="unit"/>]] as const){
 it(name+': loads 15 mobile cards, searches the complete collection and resets the visible limit',async()=>{
  const view=render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}>{component}</QueryClientProvider>);
  if(name==='unit')fireEvent.click(await screen.findByRole('button',{name:'Карточки'}));
  await screen.findByText('Показано: 15 из 41');
  expect(view.container.querySelectorAll('[data-ui="record-card"]')).toHaveLength(15);
  fireEvent.click(screen.getByRole('button',{name:'Показать ещё 15'}));
  expect(screen.getByText('Показано: 30 из 41')).toBeTruthy();
  fireEvent.change(screen.getByRole('textbox',{name:'Поиск товара'}),{target:{value:'TEST-40'}});
  expect(await screen.findByText('Показано: 1 из 41')).toBeTruthy();
  expect(screen.getByRole('link',{name:'Товар 40'})).toBeTruthy();
  expect(screen.queryByRole('button',{name:/Показать ещё/})).toBeNull();
  fireEvent.change(screen.getByRole('textbox',{name:'Поиск товара'}),{target:{value:''}});
  await waitFor(()=>expect(screen.getByText('Показано: 15 из 41')).toBeTruthy());
 });
}
it('keeps the full desktop collection and table',async()=>{
 vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
 const view=render(<QueryClientProvider client={new QueryClient()}><Prices mode="unit"/></QueryClientProvider>);
 await screen.findByText('Показано: 41 из 41');
 expect(view.container.querySelectorAll('tbody tr')).toHaveLength(41);
 expect(screen.queryByRole('button',{name:/Показать ещё/})).toBeNull();
});
