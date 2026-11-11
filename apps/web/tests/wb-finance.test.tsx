import {fireEvent,render,screen,within} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {useQuery} from '@tanstack/react-query';
import {WbFinancePage} from '../features/finance/WbFinance';
import {workspaceHref} from '../lib/workspaceHref';
import fixture from './fixtures/wb-finance.json';
import type {WbOverview} from '../features/finance/wbFinance';
const state=vi.hoisted(()=>({params:'',push:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/finance/wb',useSearchParams:()=>new URLSearchParams(state.params),useRouter:()=>({push:state.push})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'actor',tenant_id:'tenant',roles:['head'],permissions:['finance.read'],role_names:{head:'Руководитель'},demo:false})}));
vi.mock('@tanstack/react-query',()=>({useQuery:vi.fn()}));
vi.mock('../features/finance/WbFinanceCharts',()=>({WbFinanceCharts:()=> <div role="img" aria-label="Графики полного отчёта"/>}));
let data:WbOverview;
beforeEach(()=>{data=structuredClone(fixture) as WbOverview;state.params='';state.push.mockClear();vi.mocked(useQuery).mockImplementation((options:unknown)=>({data:(options as {queryKey:string[]}).queryKey[0]==='wb-finance'?data:{ready:true,total:0,items:[],has_more:false},isPending:false,error:null,refetch:vi.fn()}) as unknown as ReturnType<typeof useQuery>)});
it('hides all monetary values and charts while pages are incomplete',()=>{
 data.ready=false;data.total=null;data.daily=[];data.weeks=[];data.products=[];data.lines=[];data.reports=[];data.source={...data.source,status:'retry',pages:1,loaded_rows:10000,next_attempt_at:'2026-10-22T03:41:45Z'};
 render(<WbFinancePage/>);
 expect(screen.getByText('Ждём полный финансовый отчёт')).toBeTruthy();
 expect(screen.getByText(/10\s000 строк/)).toBeTruthy();
 expect(screen.queryByRole('img',{name:'Графики полного отчёта'})).toBeNull();
 expect(document.querySelector('[data-ui="kpi-row"]')?.textContent).not.toContain('₽');
 expect(screen.getByText('Следующая попытка')).toBeTruthy();
});
it('renders reconciliation and graphs for a verified complete report',()=>{
 render(<WbFinancePage/>);
 expect(screen.getByRole('img',{name:'Графики полного отчёта'})).toBeTruthy();
 const flow=screen.getByRole('region',{name:'Сверка начисления WB'});
 expect(within(flow).getByText(/420/)).toBeTruthy();
 expect(screen.getByRole('link',{name:'Сверить с банковским поступлением'}).getAttribute('href')).toBe('/finance/payouts/register');
});
it('resets the report when applying a new date range',()=>{
 state.params='report=wb-test%3A101&currency=RUB';render(<WbFinancePage/>);
 fireEvent.change(screen.getByLabelText('Начало периода'),{target:{value:'2026-10-15'}});
 fireEvent.submit(screen.getByRole('form',{name:'Период финансов WB'}));
 const target=String(state.push.mock.calls[0][0]);expect(target).toContain('from=2026-10-15');expect(target).not.toContain('report=');expect(target).toContain('currency=RUB');
});
it('keeps report search in the complete CSV export and links to the exact report',()=>{
 render(<WbFinancePage view="reports"/>);
 fireEvent.change(screen.getByRole('textbox',{name:'Номер отчёта или кабинет'}),{target:{value:'101'}});
 expect(screen.getByRole('link',{name:'Скачать CSV'}).getAttribute('href')).toContain('q=101');
 expect(screen.getByRole('link',{name:'№ 101'}).getAttribute('href')).toContain('report=wb-test%3A101');
});
it('does not query operations or enable exports before completion',()=>{
 data.ready=false;data.total=null;data.products=[];data.reports=[];render(<WbFinancePage view="operations"/>);
 expect(useQuery).toHaveBeenCalledWith(expect.objectContaining({queryKey:expect.arrayContaining(['wb-finance-operations']),enabled:false}));
 expect(screen.getByRole('button',{name:'CSV после загрузки'}).hasAttribute('disabled')).toBe(true);
 expect(screen.queryByRole('link',{name:'Скачать CSV'})).toBeNull();
});
it('shows missing product cost without inventing zero profit',()=>{
 data.products[0].cost_complete=false;data.products[0].profit=null;data.products[0].cogs=null;
 render(<WbFinancePage view="products"/>);
 expect(screen.getAllByRole('link',{name:'Не указана'}).length).toBeGreaterThan(0);
 const table=screen.getByRole('region',{name:'Экономика товаров WB'});expect(table.textContent).toContain('—');
});
it('shows unknown pack action while preserving verified settlement amounts',()=>{
 data.products[0].id='linked-product';data.products[0].linked=true;
 data.total!.unit_basis_known=false;data.total!.cost_complete=false;data.total!.profit=null;data.total!.cogs=null;
 data.products[0].unit_basis_known=false;data.products[0].cost_complete=false;data.products[0].profit=null;data.products[0].cogs=null;
 render(<WbFinancePage view="products"/>);
 expect(screen.getByText('Проверьте комплектацию')).toBeTruthy();
 const action=screen.getByRole('link',{name:'Проверить комплектацию'});
 expect(action.getAttribute('href')).toBe('/products/'+data.products[0].id+'/channels');
 expect(screen.queryByRole('link',{name:'Не указана'})).toBeNull();
 expect(screen.getByText('Данные периода полные')).toBeTruthy();
});
it('preserves WB filters across all tabs and does not leak them to another section',()=>{
 const params=new URLSearchParams('from=2026-10-14&to=2026-10-20&report=wb-test%3A101&currency=RUB&account_id=wb-test&q=private');
 for(const route of ['/finance/wb','/finance/wb/reports','/finance/wb/products','/finance/wb/operations']){
  const target=workspaceHref(route,'/finance/wb/reports',params);expect(target).toContain('report=wb-test%3A101');expect(target).toContain('account_id=wb-test');expect(target).not.toContain('private');
 }
 expect(workspaceHref('/finance/ozon-fees','/finance/wb',params)).toBe('/finance/ozon-fees');
});
