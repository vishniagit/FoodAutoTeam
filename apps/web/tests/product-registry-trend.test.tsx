import {beforeEach,expect,it,vi} from 'vitest';
import {render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ProductSalesTrend} from '../features/products/ProductRegistryTile';
import type {Product} from '../features/products/types';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const product={id:'p',name:'Печенье',units:12,sales_complete:true,unit_factor_confirmed:true} as Product;
const range={since:'2026-10-01',until:'2026-10-30'};
function mount(current:Product,baselineComplete=true){
 vi.mocked(api).mockImplementation(async path=>path.includes('/sales?')?{daily:[{day:'2026-10-01',provider:'wb',units:5},{day:'2026-10-30',provider:'ozon',units:7}]}:{units:6,sales_complete:baselineComplete,unit_factor_confirmed:true});
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><ProductSalesTrend product={current} range={range}/></QueryClientProvider>);
}
beforeEach(()=>{vi.mocked(api).mockReset()});
it('reads measured daily sales and checks an equally long previous period',async()=>{
 mount(product);await screen.findByRole('img',{name:'Продажи по дням: Печенье'});expect(await screen.findByText('+100 % к прошлому периоду')).toBeTruthy();
 expect(vi.mocked(api).mock.calls.some(([path])=>path.includes('summary?since=2026-09-01&until=2026-09-30'))).toBe(true);
 expect(vi.mocked(api).mock.calls.every(([,method])=>method==='GET')).toBe(true);
});
it('does not draw unloaded sales or turn them into a decline',()=>{
 mount({...product,sales_complete:false});expect(screen.getByText('Продажи загружены не полностью')).toBeTruthy();expect(screen.queryByRole('img')).toBeNull();expect(vi.mocked(api)).not.toHaveBeenCalled();
});
it('draws current measured sales while withholding a delta for incomplete history',async()=>{
 mount(product,false);await screen.findByRole('img',{name:'Продажи по дням: Печенье'});expect(screen.queryByText(/к прошлому периоду/)).toBeNull();
});
it('omits an empty trend instead of drawing a zero history or its caption',async()=>{
 vi.mocked(api).mockImplementation(async path=>path.includes('/sales?')?{daily:[]}:{units:0,sales_complete:true,unit_factor_confirmed:true});
 render(<QueryClientProvider client={new QueryClient()}><ProductSalesTrend product={product} range={range}/></QueryClientProvider>);
 await waitFor(()=>expect(vi.mocked(api)).toHaveBeenCalledTimes(2));
 expect(screen.queryByRole('img')).toBeNull();expect(screen.queryByText('Динамика по дням')).toBeNull();
});
