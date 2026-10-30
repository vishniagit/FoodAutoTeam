import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import type {ReactNode} from 'react';
import {beforeEach,expect,it,vi} from 'vitest';
import {Sales} from '../features/sales/Sales';
import {Abc} from '../features/sales/Abc';
import {SalesReport} from '../features/sales/SalesReport';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/sales',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push:vi.fn(),replace:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:[],permissions:['sales.read']})}));
vi.mock('../ui/PeriodPicker',()=>({usePeriod:()=>'&since=2026-10-01&until=2026-10-22',PeriodPicker:()=>null}));
vi.mock('../features/sales/SalesAnalytics',()=>({SalesAnalytics:()=>null}));
vi.mock('recharts',()=>({ResponsiveContainer:()=>null,BarChart:()=>null,Bar:()=>null,XAxis:()=>null,YAxis:()=>null,Tooltip:()=>null,CartesianGrid:()=>null,ReferenceLine:()=>null}));
const wrap=(node:ReactNode)=>render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}>{node}</QueryClientProvider>);
const totals={revenue:'600',returns_amount:'0',net:'600',units:6,returns:0,average:'100'};
const product=(i:number,revenue:string,units:number)=>({id:'p'+i,name:'Товар '+i,code:'T-'+i,photo_url:null,linked:true,revenue,previous_revenue:'100',units,returns:0,channels:{wb:{revenue,units}}});
const item=(i:number,grade:string,xyz:string)=>({id:'a'+i,code:'A-'+i,name:'Позиция '+i,photo_url:null,linked:true,grade,share:'10',cumulative:'10',revenue:'100',previous_revenue:'100',units:1,channels:{},previous_grade:grade,stock:[],xyz,variation:10});
const sums={sales_quantity:10,returns_quantity:2,sales_amount:'1000',returns_amount:'200',net_quantity:8,net_amount:'800'};
const line=(sku:string,sold:number,back:number,net:string)=>({...sums,sku,article:'ART-'+sku,name:'Отчёт '+sku,sales_quantity:sold,returns_quantity:back,net_amount:net});
const report={since:'2026-10-01',until:'2026-10-07',sources:[{provider:'wb',configured:true,next_retry_at:null,report:{provider:'wb',since:'2026-10-01',until:'2026-10-07',updated_at:'2026-10-08T10:00:00Z',notes:'',operation_count:3,totals:sums,daily:[],products:[line('a',5,0,'500'),line('b',10,3,'300'),line('c',2,1,'900')]}}]};
beforeEach(()=>{
 vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
 vi.mocked(api).mockImplementation(async path=>path.startsWith('/v2/sales/overview')?{since:'2026-10-01',until:'2026-10-22',previous:{since:'2026-09-01',until:'2026-09-22'},complete:true,previous_complete:true,providers:[{provider:'wb',label:'WB',name:'WB',complete:true,previous_complete:true,current:totals,previous:totals}],products:[product(1,'300',1),product(2,'200',3),product(3,'100',2)],daily:[],total:{current:totals,previous:totals},updated_at:null}
  :path.startsWith('/v2/sales/abc')?{days:90,since:'2026-08-01',until:'2026-10-28',complete:true,total:'300',stock_known:false,groups:[],weeks:8,matrix:{AX:2,BY:1},items:[item(1,'A','X'),item(2,'A','X'),item(3,'B','Y')],gone:[]}
  :path.startsWith('/marketplace-reports')?report
  :{items:[]});
});
it('sales: the header buttons reorder the products and keep focus',async()=>{
 wrap(<Sales/>);
 const table=await screen.findByRole('region',{name:'Товары'});
 const names=()=>within(table).getAllByRole('link',{name:/Товар \d/}).map(a=>a.textContent);
 expect(names()).toEqual(['Товар 1','Товар 2','Товар 3']);
 const units=within(table).getByRole('button',{name:'Шт.'});units.focus();fireEvent.click(units);
 expect(names()).toEqual(['Товар 2','Товар 3','Товар 1']);
 expect(units.isConnected).toBe(true);expect(document.activeElement).toBe(units);expect(units.getAttribute('aria-pressed')).toBe('true');
 expect(within(table).getByRole('columnheader',{name:'WB'})).toBeTruthy();
 expect(within(within(table).getAllByRole('row')[1]).getAllByRole('cell').map(c=>c.getAttribute('data-label')).slice(1)).toEqual(['WB','Выручка','Шт.','К прошлому']);
});
it('sales: platforms are one compact table with share, units and the comparison',async()=>{
 wrap(<Sales/>);
 const table=await screen.findByRole('table',{name:'Площадки'});
 expect(within(table).getAllByRole('columnheader').map(h=>h.textContent)).toEqual(['Площадка','Выручка','Доля','Шт.','Средняя','К прошлому']);
 const cells=within(within(table).getByRole('row',{name:/^WB/})).getAllByRole('cell').map(c=>c.textContent);
 expect(cells.slice(1,3)).toEqual(['100 %','6']);
 expect(screen.getAllByText('0 % к прошлому')).toHaveLength(3);
});
it('abc: a count of the groups × demand matrix filters the products and keeps focus',async()=>{
 wrap(<Abc/>);
 const matrix=await screen.findByRole('region',{name:'Группы и спрос'});
 expect(within(matrix).getAllByRole('rowheader').map(c=>c.textContent)).toEqual(['A','B','C']);
 const count=within(matrix).getByRole('button',{name:'2'});count.focus();fireEvent.click(count);
 expect(count.isConnected).toBe(true);expect(document.activeElement).toBe(count);expect(count.getAttribute('aria-pressed')).toBe('true');
 expect(screen.getByRole('heading',{name:/Товары · 2/})).toBeTruthy();
});
it('sales report: own sort keeps focus, aria-sort and the phone-card labels',async()=>{
 wrap(<SalesReport/>);
 const table=await screen.findByRole('region',{name:'Отчёт о продажах'});
 const names=()=>within(table).getAllByText(/^Отчёт [abc]$/).map(n=>n.textContent);
 expect(names()).toEqual(['Отчёт c','Отчёт a','Отчёт b']);
 expect(within(table).getAllByRole('columnheader').map(h=>h.getAttribute('aria-sort'))).toEqual([null,null,null,null,'descending']);
 const sold=within(table).getByRole('button',{name:'Продано, шт.'});sold.focus();fireEvent.click(sold);
 expect(names()).toEqual(['Отчёт b','Отчёт a','Отчёт c']);
 expect(sold.isConnected).toBe(true);expect(document.activeElement).toBe(sold);
 expect(sold.closest('th')!.getAttribute('aria-sort')).toBe('descending');
 const row=within(table).getAllByRole('row')[1];
 expect(row.getAttribute('data-ui')).toBe('record-card');
 expect(within(row).getAllByRole('cell').map(c=>c.getAttribute('data-label'))).toEqual([null,'Продано','Возвраты','Доля возвратов','Итог']);
 expect(within(row).getByText('30 %')).toBeTruthy();
});
