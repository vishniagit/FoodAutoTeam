import {fireEvent,render,screen} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {MarketplaceWorkspace,MarketplaceAnalytics,type MarketplaceAnalyticsData} from '../features/marketplaces/MarketplaceWorkspace';
import {marketplaceHref} from '../lib/marketplaceContext';
import {workspaceHref} from '../lib/workspaceHref';
import {useQuery} from '@tanstack/react-query';

const push=vi.fn();let params=new URLSearchParams(),data:MarketplaceAnalyticsData;
vi.mock('next/navigation',()=>({usePathname:()=>'/sales',useSearchParams:()=>params,useRouter:()=>({push})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({tenant_id:'demo',id:'actor',roles:['head'],permissions:['marketplace_reports.read','sales.read','catalog.read','finance.read','reviews.read']})}));
vi.mock('@tanstack/react-query',()=>({useQuery:vi.fn(()=>({data,isPending:false,error:null,refetch:vi.fn()}))}));
vi.mock('recharts',()=>({ResponsiveContainer:({children}:{children:React.ReactNode})=><div>{children}</div>,LineChart:({children}:{children:React.ReactNode})=><div>{children}</div>,Line:()=>null,XAxis:()=>null,YAxis:()=>null,CartesianGrid:()=>null,Tooltip:()=>null,Legend:()=>null}));

beforeEach(()=>{
 params=new URLSearchParams('provider=ym&from=2026-10-01&to=2026-10-24');push.mockClear();
 data={kind:'orders',title:'Заказы',since:'2026-10-01',until:'2026-10-24',complete:false,
 sources:[{account_id:'ym',provider:'ym',name:'Яндекс Маркет',status:'partial',complete:false,reason:'NO_DATA: отчёт пока недоступен',updated_at:null,period:null,available_periods:[]}],
 metrics:[{key:'orders',label:'Заказы',value:null,unit:'number'}],rows:[],columns:[],series:[{date:'2026-10-01',complete:false,values:{units:null}},{date:'2026-10-02',complete:true,values:{units:0}}],lines:[{key:'units',label:'Единицы',unit:'number'}],groups:[],weekly:[],history_started_at:null,scope_note:null,
 filters:{shops:[{id:11,name:'Магазин FBS',model:'FBS'}],models:['FBS','FBY'],warehouses:[]}};
});

it('shows missing data and confirmed zero distinctly without launching source jobs',()=>{
 render(<MarketplaceAnalytics kind="orders"/>);
 expect(screen.getByText('NO_DATA: отчёт пока недоступен')).toBeTruthy();
 fireEvent.click(screen.getByText('Таблица значений графика'));
 expect(screen.getAllByText('—').length).toBeGreaterThan(0);
 expect(screen.getByText('0')).toBeTruthy();
 expect(useQuery).toHaveBeenLastCalledWith(expect.objectContaining({queryKey:expect.arrayContaining(['marketplace-analytics']),enabled:true}));
 expect(screen.queryByRole('button',{name:/Загрузить/})).toBeNull();
});

it('uses the same primary workspace for Yandex, WB and Ozon and keeps evidence collapsed',()=>{
 render(<MarketplaceWorkspace kind="orders"><p>Existing WB and Ozon analytics</p></MarketplaceWorkspace>);
 expect(screen.getByText('Existing WB and Ozon analytics')).toBeTruthy();
 expect(screen.queryByText('NO_DATA: отчёт пока недоступен')).toBeNull();
 fireEvent.change(screen.getByRole('combobox',{name:'Площадка'}),{target:{value:'ozon'}});
 expect(push).toHaveBeenCalledWith('/sales?provider=ozon&from=2026-10-01&to=2026-10-24',{scroll:false});
});

it('keeps source-specific shop filters applied instead of showing an unfiltered shared summary',()=>{
 params.set('campaign','11');
 render(<MarketplaceWorkspace kind="orders"><p>Unfiltered summary</p></MarketplaceWorkspace>);
 expect(screen.queryByText('Unfiltered summary')).toBeNull();expect(screen.getByRole('combobox',{name:'Магазин'})).toBeTruthy();
});

it('keeps shop filtering scoped to sources that support it',()=>{
 render(<MarketplaceAnalytics kind="orders"/>);
 fireEvent.change(screen.getByRole('combobox',{name:'Магазин'}),{target:{value:'11'}});
 expect(push.mock.calls[0][0]).toContain('campaign=11');
 expect(push.mock.calls[0][0]).toContain('provider=ym');
});

it('does not invent a history before successful observations',()=>{
 data={...data,kind:'prices',title:'Цены',series:[],lines:[],filters:{shops:[],models:[],warehouses:[]}};
 render(<MarketplaceAnalytics kind="prices"/>);
 expect(screen.getByText(/с первого успешного снимка после обновления/)).toBeTruthy();
 expect(screen.getByText(/Пока точек меньше двух/)).toBeTruthy();
});

it('carries marketplace context across shared sections and keeps unrelated links intact',()=>{
 const query=new URLSearchParams('from=2026-10-01&to=2026-10-24&period=0&provider=ym&campaign=11&sku=private');
 expect(marketplaceHref('/finance','/sales',query)).toBe('/finance?from=2026-10-01&to=2026-10-24&period=0&provider=ym');
 expect(workspaceHref('/supply/stock','/sales',query)).toContain('provider=ym');
 expect(marketplaceHref('/tasks','/sales',query)).toBe('/tasks');
});
