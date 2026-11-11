import {render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {ProductEconomics,ProductStock} from '../features/products/ProductTabs';
import {SupplySummary} from '../features/supply/SupplyWorkspace';
import {api} from '../lib/api';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:[],permissions:['sales.read','finance.read']})}));
beforeEach(()=>vi.mocked(api).mockReset());

function economics(item:Record<string,unknown>){vi.mocked(api).mockResolvedValue({items:[{provider:'ym',units:0,cost:'368',profit:null,margin:null,seller_price:null,price_change:null,buyer_price:null,marketplace_discount:null,payout:null,payout_share:null,includes_logistics:false,...item}]});return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><ProductEconomics id="sku-a"/></QueryClientProvider>)}

it('keeps known cost visible and explains an unavailable profit without asking to enter it again',async()=>{
 economics({});await screen.findByText('Недостаточно данных для расчёта');
 expect(screen.getAllByText('368 ₽')).toHaveLength(2);expect(screen.getByText('За неделю нет продаж.')).toBeTruthy();expect(screen.queryByText('Укажите себестоимость')).toBeNull();
});
it('does not invent a missing report when the source gives no reason for an unknown profit',async()=>{
 economics({units:3});await screen.findByText('Источник не передал результат расчёта.');expect(screen.queryByText(/Загрузите отчёт/)).toBeNull();
});
it('displays zero cost and zero profit as known values',async()=>{
 economics({cost:'0',profit:'0',margin:'0'});await screen.findByText('маржа 0 %');expect(screen.queryByText('Недостаточно данных для расчёта')).toBeNull();expect(screen.queryByText('Укажите себестоимость')).toBeNull();expect(screen.getAllByText('0 ₽')).toHaveLength(3);
});
it('only asks for cost when cost is unknown',async()=>{
 economics({cost:null});await screen.findByText('Укажите себестоимость');expect(screen.queryByText('Недостаточно данных для расчёта')).toBeNull();
});
it('compares warehouses across marketplaces on the same scale and states the unit',()=>{
 render(<ProductStock id="sku-a" data={{missing:[],providers:[['ozon',5],['wb',758],['ym',6]].map(([provider,units])=>({provider:String(provider),total:Number(units),empty:0,updated_at:null,warehouses:[{name:'Склад '+provider,units:Number(units)}]}))}}/>);
 expect(screen.getByText('Единая шкала · шт.')).toBeTruthy();const bars=[...document.querySelectorAll<HTMLElement>('.fat-warehouses li>i')];expect(bars.map(bar=>parseFloat(bar.style.width))).toEqual([5*100/758,100,6*100/758]);
 const warehouse=screen.getByText('Склад ozon').closest('li')!;expect(within(warehouse).getByText('5 шт.')).toBeTruthy();
});
it('uses neutral supply metrics for zero while retaining alerts for nonzero values',()=>{
 render(<SupplySummary items={[{label:'Срок истёк',value:0,tone:'error'},{label:'На карантине',value:'0',tone:'error'},{label:'Просрочены',value:2,tone:'error'}]}/>);
 for(const label of ['Срок истёк','На карантине'])expect(screen.getByText(label).closest('article')?.hasAttribute('data-tone')).toBe(false);
 expect(screen.getByText('Просрочены').closest('article')?.getAttribute('data-tone')).toBe('error');
});

it('keeps an unknown pack out of confirmed warehouse totals and offers the correction',()=>{
 render(<ProductStock id="sku-a" data={{missing:[],providers:[{provider:'ozon',total:null,empty:0,updated_at:null,warehouses:[{name:'Склад с неизвестной комплектацией',units:null}]}]}}/>);
 expect(screen.getByText('Количество в учётных единицах неизвестно.')).toBeTruthy();expect(screen.getByRole('link',{name:'Проверить комплектацию'}).getAttribute('href')).toBe('/products/sku-a/channels');
 const row=screen.getByText('Склад с неизвестной комплектацией').closest('li')!;expect(within(row).getByText('— шт.')).toBeTruthy();expect(within(row).queryByText('0 шт.')).toBeNull();
});
