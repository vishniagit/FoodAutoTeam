import {render,screen} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {expect,it,vi} from 'vitest';
import {FinanceAnalytics} from '../features/finance/FinanceAnalytics';
import {SupplierPayments} from '../features/finance/SupplierPayments';
import type {FinanceOverview} from '../features/finance/Finance';
vi.mock('../lib/api',()=>({api:vi.fn(async()=>({items:[],pagination:{offset:0,limit:25,total:0,has_more:false},summary:{overdue:'0',week:'0',no_plan:0,unconfirmed:0}}))}));
vi.mock('recharts',()=>({ResponsiveContainer:()=>null,BarChart:()=>null,Bar:()=>null,Cell:()=>null,XAxis:()=>null,YAxis:()=>null,Tooltip:()=>null,CartesianGrid:()=>null,ReferenceLine:()=>null}));
it('uses a compact cost prompt without an empty ranking chart',()=>{
 const data={products:[{id:'sku',name:'Synthetic',cost:null,profit:null,revenue:'100',units:1}],providers:[],groups:[],total:{complete:true,profit:null,revenue:'100'}} as unknown as FinanceOverview;
 render(<FinanceAnalytics data={data}/>);
 expect(screen.getByRole('link',{name:'Заполнить себестоимость'}).getAttribute('href')).toBe('/finance/calculations/costs');
 expect(screen.queryByRole('heading',{name:'Товары, которые влияют на результат'})).toBeNull();
});
it('shows a single supplier empty state without zero tiles or inactive pagination',async()=>{
 const view=render(<QueryClientProvider client={new QueryClient()}><SupplierPayments/></QueryClientProvider>);
 await screen.findByText('Согласованных заказов нет');
 expect(view.container.querySelector('[data-ui="metrics"]')).toBeNull();
 expect(screen.queryByRole('button',{name:'Предыдущие заказы'})).toBeNull();
 expect(screen.queryByRole('button',{name:'Следующие заказы'})).toBeNull();
 expect(screen.queryByRole('textbox',{name:'Поиск платежа'})).toBeNull();
});
