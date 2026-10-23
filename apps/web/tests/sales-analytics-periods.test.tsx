import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {SalesTrends,type Trends} from '../features/sales/Trends';
import {PriceEffect,type Move} from '../features/sales/PriceEffect';
import {DateRangeForm} from '../ui/DateRangeForm';
import {api} from '../lib/api';
const navigation=vi.hoisted(()=>({push:vi.fn(),search:'from=2026-09-10&to=2026-09-19',path:'/sales/trends'}));
vi.mock('next/navigation',()=>({usePathname:()=>navigation.path,useSearchParams:()=>new URLSearchParams(navigation.search),useRouter:()=>({push:navigation.push})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'synthetic-owner',tenant_id:'demo',roles:['admin'],permissions:['sales.read'],role_names:{},demo:false})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const statusNames=['stopped','down','up','new','steady','few'] as const;
const data:Trends={since:'2026-09-10',until:'2026-09-19',previous:{since:'2026-08-31',until:'2026-09-09'},days:10,stop_days:10,complete:false,previous_complete:true,active_only:true,
 weeks:['2026-08-31','2026-09-07','2026-09-10','2026-09-17'],half:2,step:30,min_units:20,short_days:21,short:0,
 statuses:statusNames.map(key=>({key,name:key==='up'?'Растёт':key,count:key==='up'?1:0})),
 providers:[{key:'wb',name:'WB',complete:false,previous_complete:true},{key:'ozon',name:'Ozon',complete:true,previous_complete:true}],
 timeline:[{day:'2026-09-10',values:{wb:{units:null,revenue:null},ozon:{units:0,revenue:'0'}}},{day:'2026-09-11',values:{wb:{units:3,revenue:'300'},ozon:{units:2,revenue:'200'}}}],
 items:[{id:'active-one',name:'Активный товар',code:'SKU-ONE',photo_url:null,status:'up',units:[2,1,5,3],before:3,after:8,change:167,revenue_before:'300',revenue_after:'800',channels:[],short:false,out_of_stock:false}]};
const move:Move={id:'active-one',code:'SKU-ONE',name:'Активный товар',photo_url:null,provider:'wb',channel:'WB',week:'2026-09-01',week_end:'2026-09-07',price_before:'100',price_after:'150',price_change:50,buyer_change:50,
 units_before:'20',units_after:'15',units_change:-25,revenue_before:'2000',revenue_after:'2250',revenue_change:12.5,market_change:0,versus_market:12.5,verdict:'better',
 conclusion:{demand:'down',revenue:'up',confidence:'observed',title:'Продажи в штуках снизились, выручка выросла',text:'После повышения цены выручка выросла при меньшем количестве продаж.'}};
function mount(node:React.ReactNode){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0}}})}>{node}</QueryClientProvider>);}
beforeEach(()=>{vi.clearAllMocks();navigation.search='from=2026-09-10&to=2026-09-19';navigation.path='/sales/trends';vi.mocked(api).mockReset().mockResolvedValue(data);});

it('sends both dates and exposes platform chart data with missing days distinct from zero',async()=>{
 mount(<SalesTrends/>);await screen.findByText('Активный товар');
 expect(api).toHaveBeenCalledWith('/v2/sales/trends?since=2026-09-10&until=2026-09-19');
 expect(screen.getByRole('link',{name:'Активный товар'}).getAttribute('href')).toBe('/products/active-one/sales?from=2026-09-10&to=2026-09-19');
 expect(screen.getByText(/Текущий или предыдущий период загружен не полностью/)).toBeTruthy();
 fireEvent.click(screen.getByText('Данные графика по дням'));
 const chart=screen.getByRole('region',{name:'Продажи площадок по дням'});expect(within(chart).getByText('Нет загрузки')).toBeTruthy();expect(within(chart).getByText('0 шт.')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Выручка'}));expect(within(chart).getByText('Нет загрузки')).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Дата начала'),{target:{value:'2026-09-01'}});fireEvent.change(screen.getByLabelText('Дата окончания'),{target:{value:'2026-09-14'}});
 fireEvent.click(screen.getByRole('button',{name:'Применить период'}));expect(navigation.push).toHaveBeenCalledWith('/sales/trends?from=2026-09-01&to=2026-09-14',{scroll:false});
});

it('retains date controls for an empty result and a failed request',async()=>{
 vi.mocked(api).mockResolvedValue({...data,items:[]});const view=mount(<SalesTrends/>);
 await screen.findByText('Продаж активных товаров за выбранные периоды нет');expect(screen.getByLabelText('Дата начала')).toBeTruthy();view.unmount();
 vi.mocked(api).mockRejectedValue(Error('Период недоступен'));mount(<SalesTrends/>);await screen.findByText('Период недоступен');expect(screen.getByRole('button',{name:'Применить период'})).toHaveProperty('disabled',false);
});

it('validates reversed dates before applying a period',()=>{
 const apply=vi.fn();render(<DateRangeForm since="2026-09-20" until="2026-09-10" max="2026-10-23" onApply={apply}/>);
 fireEvent.click(screen.getByRole('button',{name:'Применить период'}));expect(screen.getByRole('alert').textContent).toContain('не позже');expect(apply).not.toHaveBeenCalled();
});

it('shows the demand and revenue conclusion alongside the observed before/after values',async()=>{
 navigation.path='/sales/price-effect';vi.mocked(api).mockResolvedValue({since:'2026-07-25',until:'2026-10-22',weeks:13,step:5,min_units:5,items:[move],counts:{better:1,same:0,worse:0,early:0}});
 mount(<PriceEffect/>);await screen.findByText(move.conclusion!.title);expect(screen.getByText(move.conclusion!.text)).toBeTruthy();
 expect(screen.getByRole('region',{name:'Изменения цены'}).textContent).toContain('2');
 await waitFor(()=>expect(screen.getByText('Активный товар')).toBeTruthy());
});
